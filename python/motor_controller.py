#!/usr/bin/env python3
"""
Shatrox Motor Control Service
Controls Waveshare Motor Driver HAT with obstacle detection
Uses PCA9685 PWM driver and TB6612FNG H-bridge motor driver
"""

import time
import threading
import socket
import os
import sys
import json
import math
import signal
import configparser
from collections import deque
from typing import Dict
import robot_ipc

try:
    import world_state
except ImportError:
    world_state = None

# GPIO for ultrasonic sensor (3.3V compatible HC-SR04-P)
try:
    import gpiod
    from gpiod.line import Direction, Value, Edge
    from gpiod import EdgeEvent
    GPIOD_AVAILABLE = True
except ImportError:
    print("ERROR: gpiod not available. Install with: pip3 install gpiod")
    GPIOD_AVAILABLE = False

# Motor driver (Waveshare PCA9685 over I2C smbus + TB6612FNG)
try:
    from WavesharePCA9685 import PCA9685 as WavesharePCA9685
    MOTOR_LIBS_AVAILABLE = True
except ImportError:
    print("ERROR: WavesharePCA9685 or smbus not available. Install python3-smbus and WavesharePCA9685.py.")
    MOTOR_LIBS_AVAILABLE = False


# ============================================================================
# CONFIGURATION
# ============================================================================

# Ultrasonic Sensor GPIO Pins (HC-SR04-P on 3.3V)
# Left sensor (mounted on left-front of robot)
SENSOR_LEFT_TRIGGER_PIN = 22   # GPIO 22
SENSOR_LEFT_ECHO_PIN = 23      # GPIO 23
# Right sensor (mounted on right-front of robot)
SENSOR_RIGHT_TRIGGER_PIN = 16  # GPIO 16 (Pin 36)
SENSOR_RIGHT_ECHO_PIN = 12     # GPIO 12 (Pin 32)

# Motor channels on PCA9685
# Waveshare Motor Driver HAT wiring:
# - Channel A (MA1, MA2): Left side motors (parallel)
# - Channel B (MB1, MB2): Right side motors (parallel)
MOTOR_LEFT_PWM = 0    # PCA9685 channel for left motors (PWMA)
MOTOR_RIGHT_PWM = 5   # PCA9685 channel for right motors (PWMB)

# Safety configuration
OBSTACLE_DISTANCE_CM = 20     # Stop if obstacle closer than this (cm)
INTER_SENSOR_DELAY = 0.05     # 50ms quiet gap between Left and Right pings (prevents acoustic cross-talk)
SENSOR_READ_INTERVAL = 0.05   # 50ms after Right ping -> ~10Hz per sensor (100ms full cycle)
OBSTACLE_CONFIRM_COUNT = 2    # Consecutive readings < threshold required before confirming obstacle
MAX_SENSOR_DISTANCE = 400     # HC-SR04-P max range

# Obstacle avoidance behavior modes
OBSTACLE_BEHAVIOR_STOP = "stop_only"       # Just stop when obstacle detected
OBSTACLE_BEHAVIOR_BACKUP = "backup"        # Stop + back up
OBSTACLE_BEHAVIOR_AVOID = "backup_and_turn" # Stop + back up + turn (full avoidance)

# Avoidance timing (seconds)
BACKUP_DURATION = 0.65     # How long to back up (trimmed from 1.0s to reduce blind reversing)
BACKUP_SPEED = 50          # Speed when backing up (0-100)
AVOID_PRE_BACKUP_WAIT_S = 0.10  # Brief settle after emergency short-brake before reversing
AVOID_POST_TURN_WAIT_S = 0.30   # Settle after turn before clear check / explore resume

# Mecanum wheel turn calibration: seconds to turn 90° at 100% speed (1000Hz floor calibrated)
MECANUM_TURN_DURATION_90DEG = 0.70  # Calibrated for 48mm Mecanum wheels

AVOID_TURN_DURATION = MECANUM_TURN_DURATION_90DEG  # Turn ~90° when avoiding
AVOID_TURN_SPEED = 100     # Speed when turning to avoid (full power for tank steering)

# Speed limits (0-100%)
DEFAULT_SPEED = 70
EXPLORE_SPEED = 50        # Calm cruise speed during explore_mode
MAX_SPEED = 100
MIN_SPEED = 0
MIN_MOTOR_THRESHOLD = 60  # Minimum PWM to overcome motor stall voltage
PWM_FREQ_HZ = 1000        # Default PCA9685 PWM frequency for DC motors (rollback: 50)
RAMP_RATE_PCT_PER_S = 220.0  # Trapezoidal slew rate in %/s (0 disables ramping)
CONTROL_LOOP_HZ = 30.0    # Ramped actuator update loop rate
EMERGENCY_BRAKE_MS = 150  # Brief TB6612FNG short-brake on emergency stop (0 = coast only)
MEDIAN_FILTER_WINDOW = 3  # Sliding median window per ultrasonic channel (1 disables)
APF_ENABLED = True        # Proportional speed-shaping + APF steering in caution zone
CAUTION_DISTANCE_CM = 60.0  # Caution envelope start distance (cm)
APF_STEER_GAIN = 0.75     # Repulsive steering bias gain in caution zone
CORNER_ESCAPE_WINDOW_S = 4.0  # Repeated block window that escalates avoidance turn angle

# Motor speed compensation (left motors run slower than right)
# Increase left motor speed by this factor to drive straight
LEFT_SPEED_COMPENSATION = 1.2  # 20% boost to left motors

# Unix socket and IPC state paths (under /run/ai-robot)
MOTOR_SOCKET = robot_ipc.MOTOR_SOCKET
MOTION_STATE_FILE = robot_ipc.MOTION_FILE
MOTOR_CONFIG_FILE = "/etc/motor-control/config.ini"

# Logging
LOG_FILE = "/var/log/shatrox-motor.log"


def _load_optional_motor_config(config_path=MOTOR_CONFIG_FILE):
    """Load optional overrides from /etc/motor-control/config.ini if present."""
    cfg = configparser.ConfigParser()
    if os.path.exists(config_path):
        try:
            cfg.read(config_path)
        except Exception:
            pass
    return cfg


# ============================================================================
# MOTOR CONTROLLER CLASS
# ============================================================================

class MotorController:
    """
    Main motor control class with obstacle detection
    """
    
    def __init__(self):
        """Initialize motor driver and ultrasonic sensor"""
        
        self.running = False
        self.obstacle_detected = False
        self.obstacle_left = False   # Left sensor detected obstacle
        self.obstacle_right = False  # Right sensor detected obstacle
        # Optional INI overrides (falls back to verified calibrated module constants)
        motor_cfg = _load_optional_motor_config(MOTOR_CONFIG_FILE)
        self.obstacle_distance_cm = max(
            5.0,
            min(200.0, motor_cfg.getfloat("sensors", "obstacle_distance_cm", fallback=OBSTACLE_DISTANCE_CM)),
        )
        self.median_window = max(
            1,
            min(5, motor_cfg.getint("sensors", "median_window", fallback=MEDIAN_FILTER_WINDOW)),
        )
        self.default_speed = max(
            MIN_SPEED,
            min(MAX_SPEED, motor_cfg.getint("motors", "default_speed", fallback=DEFAULT_SPEED)),
        )
        self.pwm_freq_hz = max(
            24,
            min(1526, motor_cfg.getint("motors", "pwm_freq_hz", fallback=PWM_FREQ_HZ)),
        )
        self.min_motor_threshold = max(
            0,
            min(90, motor_cfg.getint("motors", "min_motor_threshold", fallback=MIN_MOTOR_THRESHOLD)),
        )
        self.ramp_rate_pct_per_s = max(
            0.0,
            min(1000.0, motor_cfg.getfloat("motors", "ramp_rate_pct_per_s", fallback=RAMP_RATE_PCT_PER_S)),
        )
        self.control_hz = max(
            10.0,
            min(60.0, motor_cfg.getfloat("motors", "control_hz", fallback=CONTROL_LOOP_HZ)),
        )
        self.emergency_brake_ms = max(
            0,
            min(500, motor_cfg.getint("motors", "emergency_brake_ms", fallback=EMERGENCY_BRAKE_MS)),
        )
        self.turn_duration_90deg = max(
            0.2,
            min(3.0, motor_cfg.getfloat("motors", "turn_duration_90deg", fallback=MECANUM_TURN_DURATION_90DEG)),
        )
        self.current_speed = self.default_speed
        self.sensor_thread = None
        self.socket_thread = None
        self.control_thread = None
        
        # Obstacle avoidance settings
        cfg_behavior = motor_cfg.get("avoidance", "behavior", fallback=OBSTACLE_BEHAVIOR_AVOID).strip()
        if cfg_behavior not in (OBSTACLE_BEHAVIOR_STOP, OBSTACLE_BEHAVIOR_BACKUP, OBSTACLE_BEHAVIOR_AVOID):
            cfg_behavior = OBSTACLE_BEHAVIOR_AVOID
        self.obstacle_behavior = cfg_behavior
        self.apf_enabled = motor_cfg.getboolean("avoidance", "apf_enabled", fallback=APF_ENABLED)
        raw_caution = motor_cfg.getfloat("avoidance", "caution_distance_cm", fallback=CAUTION_DISTANCE_CM)
        self.caution_distance_cm = max(self.obstacle_distance_cm + 5.0, min(300.0, raw_caution))
        self.apf_steer_gain = max(
            0.0,
            min(2.0, motor_cfg.getfloat("avoidance", "apf_steer_gain", fallback=APF_STEER_GAIN)),
        )
        self.is_moving_forward = False  # Track if actively moving forward
        self.avoidance_in_progress = False  # Prevent re-triggering during avoidance
        self.explore_mode = False  # When True, auto-resume forward after obstacle avoidance
        
        # Last sensor readings (for status reporting) and sliding median buffers
        self.last_distance_left = MAX_SENSOR_DISTANCE
        self.last_distance_right = MAX_SENSOR_DISTANCE
        self._left_window = deque(maxlen=self.median_window)
        self._right_window = deque(maxlen=self.median_window)
        self._sensor_lock = threading.Lock()
        self._hw_lock = threading.RLock()
        self._motion_lock = threading.Lock()
        self._motion_generation = 0
        self._motion_generation_lock = threading.Lock()
        self._hold_timer = None
        self._brake_release_timer = None
        self._active_avoidance_cancel = None
        self._last_avoidance_ts = 0.0
        self._target_left = 0.0
        self._target_right = 0.0
        self._current_left = 0.0
        self._current_right = 0.0
        self._motion_action = "stopped"
        self._motion_obstacle = "none"
        self._motion_explore = False
        # Phase A3b: TTL-guarded visual clearance hint (explore_mode only; never bypasses Layer 1 safety)
        self._visual_lock = threading.Lock()
        self._visual_hint_steer = 0.0
        self._visual_hint_speed_scale = 1.0
        self._visual_hint_blocked = False
        self._visual_hint_stalled = False
        self._visual_hint_expires_at = 0.0
        self._write_motion_state("stopped", "none", force=True, explore=False)
        
        # Initialize logging
        self.log("Motor Controller initializing...")
        
        # Initialize I2C and PCA9685
        if not MOTOR_LIBS_AVAILABLE:
            raise RuntimeError("Motor libraries not available. Cannot initialize.")
        
        try:
            # Use Waveshare's PCA9685 class directly (uses smbus)
            self.pca = WavesharePCA9685(0x40, debug=False)
            self.pca.setPWMFreq(self.pwm_freq_hz)
            self.log(f"PCA9685 initialized at {self.pwm_freq_hz}Hz (Waveshare implementation)")
        except Exception as e:
            self.log(f"ERROR: Failed to initialize PCA9685: {e}")
            raise
        
        
        # Motor channel assignments (Waveshare TB6612FNG layout)
        # Motor A (Left): PWMA=0, AIN1=1, AIN2=2
        # Motor B (Right): PWMB=5, BIN1=3, BIN2=4
        self.PWMA = 0
        self.AIN1 = 1
        self.AIN2 = 2
        self.PWMB = 5
        self.BIN1 = 3
        self.BIN2 = 4
        
        self.log("Motor drivers initialized (TB6612FNG Waveshare)")
        
        # Initialize ultrasonic sensor GPIO
        if not GPIOD_AVAILABLE:
            raise RuntimeError("gpiod not available. Cannot initialize sensor.")
        
        try:
            # Configure trigger pins (output)
            trigger_settings = gpiod.LineSettings(
                direction=Direction.OUTPUT,
                output_value=Value.INACTIVE
            )
            
            # Configure echo pins (input with kernel edge timestamps for jitter-free pulse timing)
            echo_settings = gpiod.LineSettings(
                direction=Direction.INPUT,
                edge_detection=Edge.BOTH
            )
            
            # Request lines for BOTH sensors
            self.gpio_request = gpiod.request_lines(
                "/dev/gpiochip4",
                consumer="motor-sensor",
                config={
                    # Left sensor
                    SENSOR_LEFT_TRIGGER_PIN: trigger_settings,
                    SENSOR_LEFT_ECHO_PIN: echo_settings,
                    # Right sensor
                    SENSOR_RIGHT_TRIGGER_PIN: trigger_settings,
                    SENSOR_RIGHT_ECHO_PIN: echo_settings
                }
            )
            
            self.log(f"Ultrasonic sensors initialized (kernel edge timestamps):")
            self.log(f"  Left:  GPIO {SENSOR_LEFT_TRIGGER_PIN}/{SENSOR_LEFT_ECHO_PIN}")
            self.log(f"  Right: GPIO {SENSOR_RIGHT_TRIGGER_PIN}/{SENSOR_RIGHT_ECHO_PIN}")
            
        except Exception as e:
            self.log(f"ERROR: Failed to initialize sensor GPIO: {e}")
            raise
        
        # Initial stop
        self.stop()
        self.log("Motor Controller ready")
    
    
    def _write_motion_state(self, action=None, obstacle=None, force=False, explore=None):
        """Atomically publish current motion, obstacle, and explore state via shared robot_ipc."""
        with self._motion_lock:
            new_action = self._motion_action if action is None else action
            new_obstacle = self._motion_obstacle if obstacle is None else obstacle
            new_explore = bool(self.explore_mode) if explore is None else bool(explore)
            if (
                not force
                and new_action == self._motion_action
                and new_obstacle == self._motion_obstacle
                and new_explore == self._motion_explore
            ):
                return
            self._motion_action = new_action
            self._motion_obstacle = new_obstacle
            self._motion_explore = new_explore
            try:
                robot_ipc.update_motion_state(
                    action=new_action,
                    obstacle=new_obstacle,
                    force=force,
                    motion_file=MOTION_STATE_FILE,
                    explore=new_explore,
                )
            except Exception:
                pass

    def set_visual_hint(
        self,
        steer: float,
        speed_scale: float = 1.0,
        blocked: bool = False,
        ttl: float = 0.6,
        stalled: bool = False,
    ) -> dict:
        """Accept a bounded, TTL-guarded visual clearance hint while explore_mode is active.

        Hard Layer-1 guarantees:
        - Ignored unless explore_mode is active (never initiates motion on its own).
        - Clamped strictly to safe steer/speed_scale/ttl ranges.
        - Ultrasonic <20 cm avoidance, K1/voice/API stop, and explore_stop always win.
        """
        steer_raw = self._parse_finite_number(steer, "steer")
        scale_raw = self._parse_finite_number(speed_scale, "speed_scale")
        ttl_raw = self._parse_finite_number(ttl, "ttl")
        if not isinstance(blocked, bool):
            raise ValueError("Invalid blocked: must be a boolean")
        if not isinstance(stalled, bool):
            raise ValueError("Invalid stalled: must be a boolean")
        steer_val = max(-1.0, min(1.0, steer_raw))
        scale_val = max(0.25, min(1.0, scale_raw))
        ttl_val = max(0.2, min(1.0, ttl_raw))
        blocked_val = blocked
        stalled_val = stalled
        if not self.explore_mode:
            self.clear_visual_hint()
            return {"status": "ignored", "reason": "not_exploring"}
        if self.avoidance_in_progress:
            return {"status": "ignored", "reason": "avoidance"}
        with self._visual_lock:
            self._visual_hint_steer = steer_val
            self._visual_hint_speed_scale = scale_val
            self._visual_hint_blocked = blocked_val
            self._visual_hint_stalled = stalled_val
            self._visual_hint_expires_at = time.monotonic() + ttl_val
        return {
            "status": "ok",
            "action": "set_visual_hint",
            "steer": round(steer_val, 3),
            "speed_scale": round(scale_val, 3),
            "blocked": blocked_val,
            "stalled": stalled_val,
            "ttl": round(ttl_val, 3),
        }

    def clear_visual_hint(self):
        """Immediately clear any active visual clearance hint."""
        with self._visual_lock:
            self._visual_hint_steer = 0.0
            self._visual_hint_speed_scale = 1.0
            self._visual_hint_blocked = False
            self._visual_hint_stalled = False
            self._visual_hint_expires_at = 0.0

    def _get_active_visual_hint(self):
        """Return (steer, speed_scale, blocked) if a fresh hint exists in explore_mode, else None."""
        if not self.explore_mode:
            return None
        with self._visual_lock:
            if time.monotonic() >= self._visual_hint_expires_at:
                return None
            return (
                self._visual_hint_steer,
                self._visual_hint_speed_scale,
                self._visual_hint_blocked,
            )

    def _get_active_visual_stall(self):
        """Return (True, steer) if a fresh visual stall escape was requested in explore_mode."""
        if not self.explore_mode:
            return False, 0.0
        with self._visual_lock:
            if time.monotonic() >= self._visual_hint_expires_at:
                return False, 0.0
            if not getattr(self, "_visual_hint_stalled", False):
                return False, 0.0
            return True, self._visual_hint_steer

    def log(self, message: str, level: str = "INFO"):
        """Write to log file and stdout"""
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        log_line = f"[{timestamp}] [{level}] {message}"
        print(log_line, flush=True)
        
        try:
            with open(LOG_FILE, 'a') as f:
                f.write(log_line + '\n')
        except Exception:
            pass  # Ignore logging errors
    
    
    def _read_sensor(self, trigger_pin: int, echo_pin: int) -> float:
        """
        Read distance from a single HC-SR04-P ultrasonic sensor using kernel gpiod
        edge timestamps (immune to Python CPU scheduling jitter and zero busy-wait).
        Returns distance in centimeters, or MAX_SENSOR_DISTANCE if out of range.
        """
        with self._sensor_lock:
            try:
                # Drain any stale buffered edge events before triggering
                while self.gpio_request.wait_edge_events(timeout=0):
                    self.gpio_request.read_edge_events()
                
                # Send 10us trigger pulse
                self.gpio_request.set_value(trigger_pin, Value.INACTIVE)
                time.sleep(0.002)
                self.gpio_request.set_value(trigger_pin, Value.ACTIVE)
                time.sleep(0.00001)
                self.gpio_request.set_value(trigger_pin, Value.INACTIVE)
                
                # Wait for RISING then FALLING kernel edge timestamps on echo_pin
                rising_ns = None
                falling_ns = None
                start_deadline = time.monotonic() + 0.04  # Echo rises within ~0.5ms; 40ms cap
                
                while rising_ns is None:
                    remaining = start_deadline - time.monotonic()
                    if remaining <= 0 or not self.gpio_request.wait_edge_events(timeout=remaining):
                        return MAX_SENSOR_DISTANCE
                    for ev in self.gpio_request.read_edge_events():
                        if ev.line_offset != echo_pin:
                            continue
                        if ev.event_type == EdgeEvent.Type.RISING_EDGE and rising_ns is None:
                            rising_ns = ev.timestamp_ns
                        elif ev.event_type == EdgeEvent.Type.FALLING_EDGE and rising_ns is not None:
                            falling_ns = ev.timestamp_ns
                            break
                
                end_deadline = time.monotonic() + 0.03  # 30ms max pulse (~5m)
                while falling_ns is None:
                    remaining = end_deadline - time.monotonic()
                    if remaining <= 0 or not self.gpio_request.wait_edge_events(timeout=remaining):
                        return MAX_SENSOR_DISTANCE
                    for ev in self.gpio_request.read_edge_events():
                        if ev.line_offset == echo_pin and ev.event_type == EdgeEvent.Type.FALLING_EDGE:
                            falling_ns = ev.timestamp_ns
                            break
                
                pulse_duration = (falling_ns - rising_ns) / 1e9
                if pulse_duration <= 0:
                    return MAX_SENSOR_DISTANCE
                
                distance = (pulse_duration * 34300.0) / 2.0
                
                if distance < 2:
                    return 2.0
                if distance > MAX_SENSOR_DISTANCE:
                    return float(MAX_SENSOR_DISTANCE)
                return distance
                
            except Exception as e:
                self.log(f"Sensor read error: {e}", "WARNING")
                return float(MAX_SENSOR_DISTANCE)

    def get_latest_distances(self):
        """Return latest sensor readings without contending with the 10Hz monitor thread"""
        if self.running and self.sensor_thread and self.sensor_thread.is_alive():
            return self.last_distance_left, self.last_distance_right
        left = self.read_distance_left()
        right = self.read_distance_right()
        self.last_distance_left = left
        self.last_distance_right = right
        return left, right
    
    
    def read_distance_left(self) -> float:
        """Read distance from LEFT ultrasonic sensor"""
        return self._read_sensor(SENSOR_LEFT_TRIGGER_PIN, SENSOR_LEFT_ECHO_PIN)
    
    
    def read_distance_right(self) -> float:
        """Read distance from RIGHT ultrasonic sensor"""
        return self._read_sensor(SENSOR_RIGHT_TRIGGER_PIN, SENSOR_RIGHT_ECHO_PIN)
    
    
    def read_distance(self) -> float:
        """
        Read distance from BOTH sensors, return minimum (closest obstacle)
        For backward compatibility with existing code
        """
        left = self.read_distance_left()
        right = self.read_distance_right()
        self.last_distance_left = left
        self.last_distance_right = right
        return min(left, right)
    
    
    def _push_filtered_distance(self, window: deque, raw_value: float) -> float:
        """Append raw reading to sliding window and return median to reject single-ping spikes."""
        window.append(float(raw_value))
        ordered = sorted(window)
        return ordered[len(ordered) // 2]

    def _effective_stop_distance_cm(self) -> float:
        """Speed-scaled danger cutoff when APF is active and moving fast forward."""
        base = getattr(self, "obstacle_distance_cm", OBSTACLE_DISTANCE_CM)
        if not getattr(self, "apf_enabled", False) or not self.is_moving_forward:
            return base
        fwd_pct = max(0.0, min(self._current_left, self._current_right))
        if fwd_pct <= 70.0:
            return base
        # Add up to +6 cm at 100% forward speed to compensate for momentum
        extra = ((fwd_pct - 70.0) / 30.0) * 6.0
        return min(self.caution_distance_cm - 5.0, base + extra)

    def _apply_explore_apf(self, left_distance: float, right_distance: float):
        """Proportional speed-shaping and APF + optional visual valley steering in explore_mode."""
        stop_cm = self._effective_stop_distance_cm()
        caution_cm = getattr(self, "caution_distance_cm", CAUTION_DISTANCE_CM)
        span = max(1.0, caution_cm - stop_cm)
        min_d = min(left_distance, right_distance)
        vis = self._get_active_visual_hint()
        vis_steer = 0.0
        vis_scale = 1.0
        if vis is not None and not vis[2]:
            vis_steer = max(-0.55, min(0.55, float(vis[0]) * 0.80))
            vis_scale = max(0.35, min(1.0, float(vis[1])))

        if min_d >= caution_cm and (vis is None or (abs(vis_steer) < 1e-3 and vis_scale >= 0.99)):
            # Match calm explore cruise speed in clear space (no speedup vs legacy explore)
            left_pct = float(EXPLORE_SPEED)
            right_pct = float(EXPLORE_SPEED)
        else:
            if min_d < caution_cm and self.apf_enabled:
                sonar_scale = max(0.35, min(1.0, (min_d - stop_cm) / span))
                r_left = max(0.0, (caution_cm - left_distance) / span) if left_distance < caution_cm else 0.0
                r_right = max(0.0, (caution_cm - right_distance) / span) if right_distance < caution_cm else 0.0
                # ROS CCW convention: angular > 0 turns LEFT, angular < 0 turns RIGHT.
                sonar_steer = max(-0.55, min(0.55, self.apf_steer_gain * (r_right - r_left)))
            else:
                sonar_scale = 1.0
                sonar_steer = 0.0
            combined_scale = min(sonar_scale, vis_scale)
            combined_steer = max(-0.65, min(0.65, sonar_steer + vis_steer))
            left_pct, right_pct = self._mix_twist(0.35 * combined_scale, combined_steer)
        with self._hw_lock:
            if not self.running or not self.explore_mode or not self.is_moving_forward or self.avoidance_in_progress:
                return
            self._set_channel_targets_locked(left_pct, right_pct)

    def _perform_visual_valley_turn(self, prefer_left: bool):
        """Controlled in-place turn toward the clearer visual valley when depth sees a full block."""
        cancel_event = threading.Event()
        with self._hw_lock:
            if not self.running or not self.explore_mode or self.avoidance_in_progress:
                return
            self.avoidance_in_progress = True
            self._active_avoidance_cancel = cancel_event
            self.is_moving_forward = False
        self.clear_visual_hint()
        try:
            self._stop_motors(emergency=False)
            if not self._wait_avoidance(0.12, cancel_event):
                return
            turn_dur = getattr(self, "turn_duration_90deg", MECANUM_TURN_DURATION_90DEG) * 0.75
            if prefer_left:
                self.log("VISUAL BLOCK: Turning LEFT toward clearer valley", "WARNING")
                self._raw_turn_left(speed=100, duration=turn_dur)
            else:
                self.log("VISUAL BLOCK: Turning RIGHT toward clearer valley", "WARNING")
                self._raw_turn_right(speed=100, duration=turn_dur)
            self._wait_avoidance(0.15, cancel_event)
        finally:
            with self._hw_lock:
                self.avoidance_in_progress = False
                if self._active_avoidance_cancel is cancel_event:
                    self._active_avoidance_cancel = None
            if self.explore_mode and not cancel_event.is_set() and not self.obstacle_detected:
                self._raw_move_forward_continuous(speed=EXPLORE_SPEED)

    def _perform_visual_stall_escape(self, prefer_left: bool):
        """Back up and turn away when camera motion freezes during explore (e.g. chair crossbar)."""
        cancel_event = threading.Event()
        with self._hw_lock:
            if not self.running or not self.explore_mode or self.avoidance_in_progress:
                return
            self.avoidance_in_progress = True
            self._active_avoidance_cancel = cancel_event
            self.is_moving_forward = False
        self.clear_visual_hint()
        try:
            self._stop_motors(emergency=False)
            if not self._wait_avoidance(0.15, cancel_event):
                return
            turn_dur = getattr(self, "turn_duration_90deg", MECANUM_TURN_DURATION_90DEG) * 1.25
            direction = "LEFT" if prefer_left else "RIGHT"
            self.log(
                f"VISUAL STALL: Backing up {0.9:.1f}s and turning {direction} ({turn_dur:.2f}s)",
                "WARNING",
            )
            self._raw_move_backward(BACKUP_SPEED, 0.9)
            if not self._wait_avoidance(0.12, cancel_event):
                return
            if prefer_left:
                self._raw_turn_left(speed=100, duration=turn_dur)
            else:
                self._raw_turn_right(speed=100, duration=turn_dur)
            self._wait_avoidance(0.15, cancel_event)
        finally:
            with self._hw_lock:
                self.avoidance_in_progress = False
                if self._active_avoidance_cancel is cancel_event:
                    self._active_avoidance_cancel = None
            if self.explore_mode and not cancel_event.is_set() and not self.obstacle_detected:
                self._raw_move_forward_continuous(speed=EXPLORE_SPEED)

    def _ramp_compensated_duration(self, speed: int, base_duration: float) -> float:
        """Add exact integral ramp-up compensation so ramped timed turns reach target angle."""
        if base_duration <= 0.0:
            return base_duration
        rate = float(getattr(self, "ramp_rate_pct_per_s", 0.0))
        floor = float(getattr(self, "min_motor_threshold", MIN_MOTOR_THRESHOLD))
        spd = max(floor, float(speed))
        if rate <= 0.0 or spd <= floor:
            return base_duration
        t_ramp = (spd - floor) / rate
        lost_time = 0.5 * t_ramp * ((spd - floor) / spd)
        return base_duration + min(lost_time, base_duration * 0.5)

    def obstacle_monitoring_loop(self):
        """Background thread to continuously monitor for obstacles using BOTH sensors"""
        self.log(
            f"Obstacle monitoring started (dual sensors, median={self.median_window}, "
            f"confirm={OBSTACLE_CONFIRM_COUNT}, apf={self.apf_enabled}, gap={int(INTER_SENSOR_DELAY*1000)}ms)"
        )
        self.last_turn_was_left = False  # Alternate turn direction when both blocked
        left_hits = 0
        right_hits = 0
        
        while self.running:
            try:
                # Read left sensor, wait 50ms for acoustic echoes to decay, then read right sensor
                raw_left = self.read_distance_left()
                left_distance = self._push_filtered_distance(self._left_window, raw_left)
                self.last_distance_left = left_distance
                if not self.running:
                    break
                time.sleep(INTER_SENSOR_DELAY)
                
                raw_right = self.read_distance_right()
                right_distance = self._push_filtered_distance(self._right_window, raw_right)
                self.last_distance_right = right_distance
                
                # Only use confirm=1 once the >=3-sample median window is actually full;
                # while warming up (after startup or post-avoidance clear), require 2 hits.
                threshold = self._effective_stop_distance_cm()
                left_hits = (left_hits + 1) if left_distance < threshold else 0
                right_hits = (right_hits + 1) if right_distance < threshold else 0
                left_confirm = 1 if (self.median_window >= 3 and len(self._left_window) >= self.median_window) else OBSTACLE_CONFIRM_COUNT
                right_confirm = 1 if (self.median_window >= 3 and len(self._right_window) >= self.median_window) else OBSTACLE_CONFIRM_COUNT
                left_obstacle = left_hits >= left_confirm
                right_obstacle = right_hits >= right_confirm
                any_obstacle = left_obstacle or right_obstacle
                
                # Update obstacle flags
                self.obstacle_left = left_obstacle
                self.obstacle_right = right_obstacle
                
                if any_obstacle:
                    obs_side = "both" if (left_obstacle and right_obstacle) else ("left" if left_obstacle else "right")
                    self._write_motion_state(obstacle=obs_side)
                    if not self.obstacle_detected:
                        if left_obstacle and right_obstacle:
                            self.log(f"OBSTACLE DETECTED BOTH sides! L:{left_distance:.1f}cm R:{right_distance:.1f}cm", "WARNING")
                        elif left_obstacle:
                            self.log(f"OBSTACLE LEFT at {left_distance:.1f}cm", "WARNING")
                        else:
                            self.log(f"OBSTACLE RIGHT at {right_distance:.1f}cm", "WARNING")
                        self.obstacle_detected = True
                        if (
                            (self.is_moving_forward or self.explore_mode)
                            and world_state is not None
                            and world_state.is_enabled()
                        ):
                            try:
                                obs_cm = min(
                                    d for d in (left_distance, right_distance)
                                    if isinstance(d, (int, float)) and d > 0
                                )
                            except ValueError:
                                obs_cm = None
                            world_state.record_obstacle(obs_side, distance_cm=obs_cm)

                    # Actuate avoidance whenever moving forward or exploring with an obstacle
                    # present (not nested inside `if not self.obstacle_detected`, so corners
                    # immediately re-trigger avoidance instead of driving into a wall).
                    if (self.is_moving_forward or self.explore_mode) and not self.avoidance_in_progress:
                        self.perform_obstacle_avoidance(verify_clear=True)
                        left_hits = 0
                        right_hits = 0
                        self._left_window.clear()
                        self._right_window.clear()
                        self.obstacle_detected = False
                        self.obstacle_left = False
                        self.obstacle_right = False
                else:
                    if self.obstacle_detected:
                        self.log(f"Obstacles cleared (L:{left_distance:.1f}cm R:{right_distance:.1f}cm)")
                        self.obstacle_detected = False
                    self._write_motion_state(obstacle="none")
                    if (
                        self.explore_mode
                        and not self.is_moving_forward
                        and not self.avoidance_in_progress
                        and left_hits == 0
                        and right_hits == 0
                    ):
                        self._raw_move_forward_continuous(speed=EXPLORE_SPEED)
                    elif (
                        self.explore_mode
                        and self.is_moving_forward
                        and not self.avoidance_in_progress
                    ):
                        stalled, stall_steer = self._get_active_visual_stall()
                        if stalled:
                            if abs(stall_steer) < 0.05:
                                self.last_turn_was_left = not getattr(self, "last_turn_was_left", False)
                                prefer_left = self.last_turn_was_left
                            else:
                                prefer_left = stall_steer >= 0.0
                            self._perform_visual_stall_escape(prefer_left=prefer_left)
                        else:
                            vis_hint = self._get_active_visual_hint()
                            if vis_hint is not None and vis_hint[2]:
                                self._perform_visual_valley_turn(prefer_left=(vis_hint[0] >= 0.0))
                            elif self.apf_enabled or vis_hint is not None:
                                self._apply_explore_apf(left_distance, right_distance)
                
                time.sleep(SENSOR_READ_INTERVAL)
                
            except Exception as e:
                self.log(f"Obstacle monitoring error: {e}", "ERROR")
                time.sleep(1)
        
        self.log("Obstacle monitoring stopped")
    
    
    def _wait_avoidance(self, duration: float, cancel_event) -> bool:
        """Sleep during avoidance, aborting immediately if stop()/shutdown() fires."""
        if duration <= 0:
            return not (cancel_event is not None and cancel_event.is_set())
        if cancel_event is None:
            time.sleep(duration)
            return True
        if cancel_event.is_set():
            return False
        # Poll in small slices or wait directly on cancel_event so stop() wakes immediately.
        return not cancel_event.wait(duration)

    def perform_obstacle_avoidance(self, verify_clear: bool = False):
        """
        Execute obstacle avoidance routine based on configured behavior mode.
        Called when obstacle detected while moving forward or exploring.
        """
        self.clear_visual_hint()
        cancel_event = threading.Event()
        with self._hw_lock:
            self._active_avoidance_cancel = cancel_event
            self.avoidance_in_progress = True
            self.is_moving_forward = False
            self._invalidate_motion_generation()

        try:
            # First, always stop motors with active short-brake (preserve explore_mode)
            self._stop_motors(emergency=True)
            self.log(f"Avoidance: behavior={self.obstacle_behavior}")

            if cancel_event.is_set():
                return

            if self.obstacle_behavior == OBSTACLE_BEHAVIOR_STOP:
                # Just stop - no further action
                self.log("Avoidance: stop only")

            elif self.obstacle_behavior == OBSTACLE_BEHAVIOR_BACKUP:
                # Back up only
                self.log(f"Avoidance: backing up for {BACKUP_DURATION}s")
                if not self._wait_avoidance(AVOID_PRE_BACKUP_WAIT_S, cancel_event):
                    return
                self._raw_move_backward(BACKUP_SPEED, BACKUP_DURATION)

            elif self.obstacle_behavior == OBSTACLE_BEHAVIOR_AVOID:
                # Full avoidance: back up + turn AWAY from obstacle
                now = time.monotonic()
                escalated = (
                    self._last_avoidance_ts > 0.0
                    and (now - self._last_avoidance_ts) <= CORNER_ESCAPE_WINDOW_S
                )
                self._last_avoidance_ts = now
                turn_duration = AVOID_TURN_DURATION * (1.6 if escalated else 1.0)
                if escalated:
                    self.log(
                        f"Avoidance: repeated block within {CORNER_ESCAPE_WINDOW_S:.0f}s, "
                        f"escalating turn to {turn_duration:.2f}s"
                    )
                self.log(f"Avoidance: backing up for {BACKUP_DURATION}s")
                if not self._wait_avoidance(AVOID_PRE_BACKUP_WAIT_S, cancel_event):
                    return
                self._raw_move_backward(BACKUP_SPEED, BACKUP_DURATION)
                if cancel_event.is_set():
                    return

                # Smart directional avoidance based on which sensor(s) detected obstacle
                if self.obstacle_left and self.obstacle_right:
                    # Both sides blocked: alternate turn direction to avoid loops
                    if self.last_turn_was_left:
                        self.log(f"Avoidance: BOTH blocked, turning RIGHT for {turn_duration:.2f}s")
                        self._raw_turn_right(AVOID_TURN_SPEED, turn_duration)
                        self.last_turn_was_left = False
                    else:
                        self.log(f"Avoidance: BOTH blocked, turning LEFT for {turn_duration:.2f}s")
                        self._raw_turn_left(AVOID_TURN_SPEED, turn_duration)
                        self.last_turn_was_left = True
                elif self.obstacle_left:
                    # Left obstacle: turn RIGHT (away from obstacle)
                    self.log(f"Avoidance: LEFT obstacle, turning RIGHT for {turn_duration:.2f}s")
                    self._raw_turn_right(AVOID_TURN_SPEED, turn_duration)
                    self.last_turn_was_left = False
                else:
                    # Right obstacle: turn LEFT (away from obstacle)
                    self.log(f"Avoidance: RIGHT obstacle, turning LEFT for {turn_duration:.2f}s")
                    self._raw_turn_left(AVOID_TURN_SPEED, turn_duration)
                    self.last_turn_was_left = True

                if not cancel_event.is_set():
                    self.log("Avoidance complete")

        except Exception as e:
            self.log(f"Avoidance error: {e}", "ERROR")
            self._stop_motors()

        finally:
            cancelled = cancel_event.is_set()
            if cancelled:
                self._stop_motors()

            # EXPLORE MODE: Auto-resume forward movement after avoidance if not cancelled
            if not cancelled and self.explore_mode and self.running:
                if self._wait_avoidance(AVOID_POST_TURN_WAIT_S, cancel_event) and self.explore_mode and self.running:
                    can_resume = True
                    if verify_clear:
                        threshold = getattr(self, "obstacle_distance_cm", OBSTACLE_DISTANCE_CM)
                        left_d = self.read_distance_left()
                        self.last_distance_left = left_d
                        if not self._wait_avoidance(INTER_SENSOR_DELAY, cancel_event):
                            can_resume = False
                        else:
                            right_d = self.read_distance_right()
                            self.last_distance_right = right_d
                            if left_d < threshold or right_d < threshold:
                                self.log(
                                    f"Explore mode: path still blocked (L:{left_d:.1f}cm R:{right_d:.1f}cm), holding forward",
                                    "WARNING",
                                )
                                can_resume = False
                    if can_resume and not cancel_event.is_set() and self.explore_mode and self.running:
                        self.log("Explore mode: resuming forward movement")
                        self._raw_move_forward_continuous(speed=50)

            with self._hw_lock:
                if self._active_avoidance_cancel is cancel_event:
                    self._active_avoidance_cancel = None
                self.avoidance_in_progress = False

    def _raw_move_backward(self, speed: int, duration: float):
        """Internal: move backward without obstacle checks (for avoidance)"""
        cancel_event = self._active_avoidance_cancel
        if cancel_event is not None and cancel_event.is_set():
            return
        with self._hw_lock:
            # Re-check under the hardware lock: stop() may have fired while we waited.
            if cancel_event is not None and cancel_event.is_set():
                return
            self._write_motion_state(action="moving_backward")
            self._set_channel_targets_locked(-float(speed), -float(speed))
        self._wait_avoidance(duration, cancel_event)
        self._stop_motors()  # Don't clear explore_mode

    def _raw_move_forward_continuous(self, speed: int):
        """Internal: start continuous forward without obstacle check (for explore resume)"""
        with self._hw_lock:
            # stop()/explore_stop()/shutdown() clear explore_mode or cancel_event under this
            # lock; never energize motors if cancellation won the race.
            cancel_event = self._active_avoidance_cancel
            if (
                not self.running
                or not self.explore_mode
                or (cancel_event is not None and cancel_event.is_set())
            ):
                self.is_moving_forward = False
                return
            self.is_moving_forward = True
            self._write_motion_state(action="exploring")
            self.log(f"FORWARD at {speed}% (explore resume)")
            self._set_channel_targets_locked(float(speed), float(speed))

    def _raw_turn_left(self, speed: int, duration: float):
        """Internal: turn left without clearing explore_mode (for avoidance)
        TANK STEERING: Left forward, Right backward - rotates left
        """
        cancel_event = self._active_avoidance_cancel
        if cancel_event is not None and cancel_event.is_set():
            return
        with self._hw_lock:
            # Re-check under the hardware lock: stop() may have fired while we waited.
            if cancel_event is not None and cancel_event.is_set():
                return
            self._write_motion_state(action="turning_left")
            self._set_channel_targets_locked(float(speed), -float(speed))
        self._wait_avoidance(self._ramp_compensated_duration(speed, duration), cancel_event)
        self._stop_motors()

    def _raw_turn_right(self, speed: int, duration: float):
        """Internal: turn right without clearing explore_mode (for avoidance)
        TANK STEERING: Left backward, Right forward - rotates right
        """
        cancel_event = self._active_avoidance_cancel
        if cancel_event is not None and cancel_event.is_set():
            return
        with self._hw_lock:
            # Re-check under the hardware lock: stop() may have fired while we waited.
            if cancel_event is not None and cancel_event.is_set():
                return
            self._write_motion_state(action="turning_right")
            self._set_channel_targets_locked(-float(speed), float(speed))
        self._wait_avoidance(self._ramp_compensated_duration(speed, duration), cancel_event)
        self._stop_motors()
    
    
    def set_motor_direction(self, motor, direction):
        """
        Set motor direction using Waveshare TB6612FNG logic
        motor: 0=left(A), 1=right(B)
        direction: 'forward', 'backward', 'brake', or 'stop'
        """
        with self._hw_lock:
            if motor == 0:  # Motor A (left)
                if direction == 'forward':
                    self.pca.setLevel(self.AIN1, 0)
                    self.pca.setLevel(self.AIN2, 1)
                elif direction == 'backward':
                    self.pca.setLevel(self.AIN1, 1)
                    self.pca.setLevel(self.AIN2, 0)
                elif direction == 'brake':
                    self.pca.setLevel(self.AIN1, 1)
                    self.pca.setLevel(self.AIN2, 1)
                else:  # stop (coast)
                    self.pca.setLevel(self.AIN1, 0)
                    self.pca.setLevel(self.AIN2, 0)
            else:  # Motor B (right)
                if direction == 'forward':
                    self.pca.setLevel(self.BIN1, 0)
                    self.pca.setLevel(self.BIN2, 1)
                elif direction == 'backward':
                    self.pca.setLevel(self.BIN1, 1)
                    self.pca.setLevel(self.BIN2, 0)
                elif direction == 'brake':
                    self.pca.setLevel(self.BIN1, 1)
                    self.pca.setLevel(self.BIN2, 1)
                else:  # stop (coast)
                    self.pca.setLevel(self.BIN1, 0)
                    self.pca.setLevel(self.BIN2, 0)

    def set_motor_speed(self, motor, speed, apply_threshold: bool = True):
        """
        Set motor speed using PWM duty cycle (0-100%)
        motor: 0=left(A), 1=right(B)
        speed: 0-100, with optional minimum stall threshold applied
        Left motor gets compensated to balance asymmetric motor speeds.
        """
        if speed > 100:
            speed = 100
        if speed < 0:
            speed = 0

        threshold = getattr(self, "min_motor_threshold", MIN_MOTOR_THRESHOLD)
        if apply_threshold and speed > 0 and speed < threshold:
            speed = threshold

        with self._hw_lock:
            if motor == 0:  # Motor A (Left) - apply compensation for slower left side
                compensated_speed = min(100, int(speed * LEFT_SPEED_COMPENSATION))
                self.pca.setDutycycle(self.PWMA, compensated_speed)
            else:  # Motor B (Right)
                self.pca.setDutycycle(self.PWMB, int(speed))

    def _cancel_brake_timer_locked(self):
        """Cancel any pending short-brake release timer (caller holds _hw_lock)."""
        timer = getattr(self, "_brake_release_timer", None)
        if timer is not None:
            try:
                timer.cancel()
            except Exception:
                pass
            self._brake_release_timer = None

    def _normalize_target_pct(self, signed_speed: float) -> float:
        """Clamp signed speed to [-100, 100] and enforce min_motor_threshold on non-zero targets."""
        mag = min(100.0, abs(float(signed_speed)))
        if mag < 0.5:
            return 0.0
        threshold = float(getattr(self, "min_motor_threshold", MIN_MOTOR_THRESHOLD))
        if mag < threshold:
            mag = threshold
        return mag if signed_speed > 0 else -mag

    def _write_hw_signed_locked(self, left_signed: float, right_signed: float, apply_threshold: bool = False):
        """Write signed [-100, 100] left/right commands to PCA9685 (caller holds _hw_lock)."""
        for motor, val in ((0, left_signed), (1, right_signed)):
            mag = min(100.0, abs(float(val)))
            if mag < 0.5:
                self.set_motor_speed(motor, 0, apply_threshold=False)
                self.set_motor_direction(motor, 'stop')
            else:
                self.set_motor_speed(motor, int(round(mag)), apply_threshold=apply_threshold)
                self.set_motor_direction(motor, 'forward' if val > 0 else 'backward')

    def _ramping_active(self) -> bool:
        """True when background 30Hz ramp loop is running with positive slew rate."""
        return (
            getattr(self, "ramp_rate_pct_per_s", 0.0) > 0.0
            and self.control_thread is not None
            and self.control_thread.is_alive()
        )

    def _set_channel_targets_locked(self, left_signed: float, right_signed: float, immediate: bool = False):
        """Set signed [-100, 100] left/right targets; apply immediately if ramp loop is inactive."""
        self._cancel_brake_timer_locked()
        left_norm = self._normalize_target_pct(left_signed)
        right_norm = self._normalize_target_pct(right_signed)
        self._target_left = left_norm
        self._target_right = right_norm
        if immediate or not self._ramping_active():
            self._current_left = left_norm
            self._current_right = right_norm
            self._write_hw_signed_locked(left_norm, right_norm, apply_threshold=True)

    def _ramp_step(self, dt: float) -> bool:
        """Advance current signed speeds toward target by slew limit; returns True if hardware updated."""
        rate = getattr(self, "ramp_rate_pct_per_s", 0.0)
        with self._hw_lock:
            if rate <= 0.0:
                if self._current_left == self._target_left and self._current_right == self._target_right:
                    return False
                self._current_left = self._target_left
                self._current_right = self._target_right
                self._write_hw_signed_locked(self._current_left, self._current_right, apply_threshold=True)
                return True
            max_delta = rate * max(0.0, float(dt))
            deadband = float(getattr(self, "min_motor_threshold", MIN_MOTOR_THRESHOLD))
            cutoff = deadband * 0.75
            changed = False
            for attr_cur, attr_tgt in (("_current_left", "_target_left"), ("_current_right", "_target_right")):
                cur = getattr(self, attr_cur)
                tgt = getattr(self, attr_tgt)
                diff = tgt - cur
                if abs(diff) <= 1e-6:
                    continue
                if abs(cur) < 0.5 and abs(tgt) >= 0.5:
                    # Skip the stalled-coil deadband on start to prevent pre-spin PWM whine
                    start_mag = min(abs(tgt), max(deadband, max_delta))
                    nxt = start_mag if tgt > 0 else -start_mag
                elif (cur > 0 and tgt < 0) or (cur < 0 and tgt > 0):
                    # Reversing: ramp down to zero first, snapping past stall cutoff
                    if abs(cur) <= max_delta or (abs(cur) - max_delta) < cutoff:
                        nxt = 0.0
                    else:
                        nxt = cur - max_delta if cur > 0 else cur + max_delta
                elif abs(tgt) < 0.5:
                    # Decelerating to rest: snap to zero once below running stall cutoff
                    if abs(cur) <= max_delta or (abs(cur) - max_delta) < cutoff:
                        nxt = 0.0
                    else:
                        nxt = cur - max_delta if cur > 0 else cur + max_delta
                elif abs(diff) <= max_delta:
                    nxt = tgt
                else:
                    nxt = cur + (max_delta if diff > 0 else -max_delta)
                setattr(self, attr_cur, nxt)
                changed = True
            if changed:
                self._write_hw_signed_locked(self._current_left, self._current_right, apply_threshold=False)
            return changed

    def _control_loop(self):
        """Background 30Hz trapezoidal ramp control loop."""
        period = 1.0 / max(10.0, getattr(self, "control_hz", CONTROL_LOOP_HZ))
        last = time.monotonic()
        while self.running:
            time.sleep(period)
            now = time.monotonic()
            dt = min(0.2, max(0.001, now - last))
            last = now
            try:
                self._ramp_step(dt)
            except Exception as e:
                self.log(f"Control loop error: {e}", "ERROR")

    def _mix_twist(self, linear: float, angular: float):
        """Mix ROS-style (linear, angular) in [-1, 1] into chassis-signed (left_pct, right_pct).

        On this chassis wiring: turn_left = Ch0 fwd (+), Ch1 bwd (-); turn_right = Ch0 bwd (-), Ch1 fwd (+).
        Therefore with ROS CCW convention (angular > 0 = turn left):
            ch_left = linear + angular
            ch_right = linear - angular
        Normalized proportionally when max(|L|, |R|) > 1.0 so arc curvature is preserved.
        """
        lin = max(-1.0, min(1.0, float(linear)))
        ang = max(-1.0, min(1.0, float(angular)))
        raw_left = lin + ang
        raw_right = lin - ang
        peak = max(abs(raw_left), abs(raw_right))
        if peak > 1.0:
            raw_left /= peak
            raw_right /= peak

        threshold = float(getattr(self, "min_motor_threshold", MIN_MOTOR_THRESHOLD))

        def _scale(val: float) -> float:
            mag = abs(val)
            if mag < 0.05:
                return 0.0
            eff = threshold + (100.0 - threshold) * ((mag - 0.05) / 0.95)
            eff = max(threshold, min(100.0, eff))
            return eff if val > 0 else -eff

        return _scale(raw_left), _scale(raw_right)

    def _stop_motors(self, emergency: bool = False):
        """Internal: Stop motors without clearing explore_mode (for avoidance routines).

        When emergency=True and motors were energized, briefly applies TB6612FNG
        short-brake (IN1=1, IN2=1, PWM=0) before releasing to coast.
        """
        with self._hw_lock:
            self._cancel_brake_timer_locked()
            was_moving = (
                abs(self._current_left) >= 0.5
                or abs(self._current_right) >= 0.5
                or abs(self._target_left) >= 0.5
                or abs(self._target_right) >= 0.5
            )
            self._target_left = 0.0
            self._target_right = 0.0
            self._current_left = 0.0
            self._current_right = 0.0
            self._write_motion_state(action="stopped")
            try:
                self.set_motor_speed(0, 0, apply_threshold=False)
                self.set_motor_speed(1, 0, apply_threshold=False)
                brake_ms = getattr(self, "emergency_brake_ms", 0)
                if emergency and was_moving and brake_ms > 0:
                    self.set_motor_direction(0, 'brake')
                    self.set_motor_direction(1, 'brake')
                    with self._motion_generation_lock:
                        brake_gen = self._motion_generation

                    def _release_brake():
                        with self._hw_lock:
                            with self._motion_generation_lock:
                                cur_gen = self._motion_generation
                            if (
                                cur_gen != brake_gen
                                or abs(self._target_left) >= 0.5
                                or abs(self._target_right) >= 0.5
                            ):
                                return
                            self._brake_release_timer = None
                            try:
                                self.set_motor_direction(0, 'stop')
                                self.set_motor_direction(1, 'stop')
                            except Exception:
                                pass

                    timer = threading.Timer(brake_ms / 1000.0, _release_brake)
                    timer.daemon = True
                    self._brake_release_timer = timer
                    timer.start()
                else:
                    self.set_motor_direction(0, 'stop')
                    self.set_motor_direction(1, 'stop')
            except Exception as e:
                self.log(f"Stop motors error: {e}", "ERROR")

    def _next_motion_generation(self):
        """Return a new generation token; older timed actions become stale."""
        with self._motion_generation_lock:
            self._motion_generation += 1
            return self._motion_generation

    def _invalidate_motion_generation(self):
        """Invalidate all pending timed-stop callbacks."""
        with self._motion_generation_lock:
            self._motion_generation += 1

    def _cancel_hold_timer_locked(self):
        """Cancel any pending dead-man hold watchdog timer (caller holds _hw_lock)."""
        timer = getattr(self, "_hold_timer", None)
        if timer is not None:
            try:
                timer.cancel()
            except Exception:
                pass
            self._hold_timer = None

    def _schedule_timed_stop(self, generation, duration, label):
        """Stop motors after duration only if this action is still current."""
        if duration <= 0:
            return
        def _finish():
            time.sleep(duration)
            with self._hw_lock:
                with self._motion_generation_lock:
                    current = self._motion_generation
                if current != generation:
                    self.log(f"{label} completion ignored (superseded)", "DEBUG")
                    return
                self.log(f"{label} complete")
                self.explore_mode = False
                self.is_moving_forward = False
                self._stop_motors()
        thread = threading.Thread(target=_finish, daemon=True, name="MotorTimedStop")
        thread.start()

    def start_move_forward(self, speed: int = None, duration: float = 0):
        """Start non-blocking forward move (socket command path)."""
        if self.obstacle_detected:
            self.log("Cannot move forward: obstacle detected", "WARNING")
            return False
        speed = self.current_speed if speed is None else speed
        speed = max(MIN_SPEED, min(MAX_SPEED, speed))
        with self._hw_lock:
            self._cancel_hold_timer_locked()
            generation = self._next_motion_generation()
            if speed == 0:
                self.is_moving_forward = False
                self.explore_mode = False
                self._stop_motors()
                return True
            self.is_moving_forward = True
            self._write_motion_state(action="exploring" if self.explore_mode else "moving_forward")
            self.log(f"FORWARD at {speed}%")
            self._set_channel_targets_locked(float(speed), float(speed))
        self._schedule_timed_stop(generation, duration, "FORWARD")
        return True

    def start_move_backward(self, speed: int = None, duration: float = 0):
        """Start non-blocking backward move (socket command path)."""
        speed = self.current_speed if speed is None else speed
        speed = max(MIN_SPEED, min(MAX_SPEED, speed))
        with self._hw_lock:
            self._cancel_hold_timer_locked()
            generation = self._next_motion_generation()
            self.is_moving_forward = False
            self.explore_mode = False
            if speed == 0:
                self._stop_motors()
                return True
            self._write_motion_state(action="moving_backward")
            self.log(f"BACKWARD at {speed}%")
            self._set_channel_targets_locked(-float(speed), -float(speed))
        self._schedule_timed_stop(generation, duration, "BACKWARD")
        return True

    def start_turn_left(self, speed: int = None, angle: float = 90):
        """Start non-blocking left turn (socket command path)."""
        speed = 100 if speed is None else speed
        speed = max(MIN_SPEED, min(MAX_SPEED, speed))
        threshold = max(1, getattr(self, "min_motor_threshold", MIN_MOTOR_THRESHOLD))
        base_duration = (angle / 90.0) * getattr(self, "turn_duration_90deg", MECANUM_TURN_DURATION_90DEG)
        duration = self._ramp_compensated_duration(speed, base_duration * (100.0 / max(speed, threshold)))
        with self._hw_lock:
            self._cancel_hold_timer_locked()
            generation = self._next_motion_generation()
            self.is_moving_forward = False
            self.explore_mode = False
            if speed == 0 or angle <= 0:
                self._stop_motors()
                return True
            self._write_motion_state(action="turning_left")
            self.log(f"TURN LEFT ~{angle}° at {speed}% duration:{duration:.2f}s")
            self._set_channel_targets_locked(float(speed), -float(speed))
        self._schedule_timed_stop(generation, duration, "TURN LEFT")
        return True

    def start_turn_right(self, speed: int = None, angle: float = 90):
        """Start non-blocking right turn (socket command path)."""
        speed = 100 if speed is None else speed
        speed = max(MIN_SPEED, min(MAX_SPEED, speed))
        threshold = max(1, getattr(self, "min_motor_threshold", MIN_MOTOR_THRESHOLD))
        base_duration = (angle / 90.0) * getattr(self, "turn_duration_90deg", MECANUM_TURN_DURATION_90DEG)
        duration = self._ramp_compensated_duration(speed, base_duration * (100.0 / max(speed, threshold)))
        with self._hw_lock:
            self._cancel_hold_timer_locked()
            generation = self._next_motion_generation()
            self.is_moving_forward = False
            self.explore_mode = False
            if speed == 0 or angle <= 0:
                self._stop_motors()
                return True
            self._write_motion_state(action="turning_right")
            self.log(f"TURN RIGHT ~{angle}° at {speed}% duration:{duration:.2f}s")
            self._set_channel_targets_locked(-float(speed), float(speed))
        self._schedule_timed_stop(generation, duration, "TURN RIGHT")
        return True

    def start_hold_drive(self, direction: str, speed: int = None, ttl: float = 0.55) -> bool:
        """Drive continuously while a dead-man heartbeat refreshes within ttl seconds."""
        direction_map = {
            "forward": ("moving_forward", 1.0, 1.0),
            "move_forward": ("moving_forward", 1.0, 1.0),
            "backward": ("moving_backward", -1.0, -1.0),
            "move_backward": ("moving_backward", -1.0, -1.0),
            "left": ("turning_left", 1.0, -1.0),
            "turn_left": ("turning_left", 1.0, -1.0),
            "right": ("turning_right", -1.0, 1.0),
            "turn_right": ("turning_right", -1.0, 1.0),
        }
        spec = direction_map.get(str(direction or "").strip().lower())
        if spec is None:
            raise ValueError(f"Invalid hold_drive direction: {direction}")
        motion_state, left_sign, right_sign = spec
        if motion_state == "moving_forward" and self.obstacle_detected:
            self.log("Cannot hold-drive forward: obstacle detected", "WARNING")
            return False

        speed = self.current_speed if speed is None else speed
        speed = max(MIN_SPEED, min(MAX_SPEED, int(speed)))
        ttl = max(0.2, min(1.0, float(ttl)))

        with self._hw_lock:
            self._cancel_hold_timer_locked()
            generation = self._next_motion_generation()
            self.explore_mode = False
            if speed == 0:
                self.is_moving_forward = False
                self._stop_motors()
                return True
            self.is_moving_forward = (motion_state == "moving_forward")
            self._write_motion_state(action=motion_state)
            self._set_channel_targets_locked(left_sign * speed, right_sign * speed)

            def _expire():
                with self._hw_lock:
                    with self._motion_generation_lock:
                        current = self._motion_generation
                    if current != generation:
                        return
                    self._hold_timer = None
                    self.is_moving_forward = False
                    self.explore_mode = False
                    self._stop_motors()

            timer = threading.Timer(ttl, _expire)
            timer.daemon = True
            self._hold_timer = timer
            timer.start()
        return True

    def start_drive_twist(self, linear: float, angular: float, ttl: float = 0.55) -> bool:
        """Drive continuously with ROS-style Twist(linear, angular) and dead-man TTL auto-stop.

        linear  in [-1.0, 1.0]: +1 forward, -1 backward
        angular in [-1.0, 1.0]: +1 turn left (CCW), -1 turn right (CW)
        """
        lin = max(-1.0, min(1.0, float(linear)))
        ang = max(-1.0, min(1.0, float(angular)))
        ttl = max(0.2, min(1.0, float(ttl)))

        if abs(lin) < 0.02 and abs(ang) < 0.02:
            with self._hw_lock:
                self._cancel_hold_timer_locked()
                self._next_motion_generation()
                self.is_moving_forward = False
                self.explore_mode = False
                self._stop_motors(emergency=False)
            return True

        if lin > 0.05 and self.obstacle_detected:
            self.log("Cannot drive_twist forward: obstacle detected", "WARNING")
            return False

        # Proportional speed-shaping in caution zone when driving forward manually
        if lin > 0.05 and getattr(self, "apf_enabled", False):
            stop_cm = self._effective_stop_distance_cm()
            caution_cm = getattr(self, "caution_distance_cm", CAUTION_DISTANCE_CM)
            min_d = min(self.last_distance_left, self.last_distance_right)
            if min_d < caution_cm:
                span = max(1.0, caution_cm - stop_cm)
                v_scale = max(0.15, min(1.0, (min_d - stop_cm) / span))
                lin *= v_scale

        left_pct, right_pct = self._mix_twist(lin, ang)
        if abs(lin) >= abs(ang):
            motion_state = "moving_forward" if lin >= 0 else "moving_backward"
        else:
            motion_state = "turning_left" if ang >= 0 else "turning_right"

        with self._hw_lock:
            self._cancel_hold_timer_locked()
            generation = self._next_motion_generation()
            self.explore_mode = False
            if abs(left_pct) < 0.5 and abs(right_pct) < 0.5:
                self.is_moving_forward = False
                self._stop_motors(emergency=False)
                return True
            self.is_moving_forward = (lin > 0.05)
            self._write_motion_state(action=motion_state)
            self._set_channel_targets_locked(left_pct, right_pct)

            def _expire():
                with self._hw_lock:
                    with self._motion_generation_lock:
                        current = self._motion_generation
                    if current != generation:
                        return
                    self._hold_timer = None
                    self.is_moving_forward = False
                    self.explore_mode = False
                    self._stop_motors(emergency=False)

            timer = threading.Timer(ttl, _expire)
            timer.daemon = True
            self._hold_timer = timer
            timer.start()
        return True

    def stop(self):
        """Stop all motors immediately (clears explore mode and aborts avoidance)"""
        self.log("STOP")
        self.clear_visual_hint()
        with self._hw_lock:
            self._cancel_hold_timer_locked()
            if self._active_avoidance_cancel is not None:
                self._active_avoidance_cancel.set()
            self._invalidate_motion_generation()
            self.explore_mode = False  # Clear explore mode on explicit stop
            self.is_moving_forward = False  # Clear forward movement flag
            self._stop_motors(emergency=True)

    def move_forward(self, speed: int = None, duration: float = 0):
        """
        Move forward at specified speed (0-100%)
        If duration > 0, move for that many seconds then stop
        If duration == 0, continue moving until stop() is called
        """
        if self.obstacle_detected:
            self.log("Cannot move forward: obstacle detected", "WARNING")
            return False

        speed = self.current_speed if speed is None else speed
        speed = max(MIN_SPEED, min(MAX_SPEED, speed))
        with self._hw_lock:
            self._next_motion_generation()
            if speed == 0:
                self.is_moving_forward = False
                self._stop_motors()
                return True
            # Set flag BEFORE starting movement (for obstacle detection)
            self.is_moving_forward = True
            self._write_motion_state(action="exploring" if self.explore_mode else "moving_forward")
            self.log(f"FORWARD at {speed}%")
            self._set_channel_targets_locked(float(speed), float(speed))

        if duration > 0:
            time.sleep(duration)
            self.stop()  # This will clear is_moving_forward

        return True

    def move_backward(self, speed: int = None, duration: float = 0):
        """
        Move backward at specified speed (0-100%)
        If duration > 0, move for that many seconds then stop
        """
        speed = self.current_speed if speed is None else speed
        speed = max(MIN_SPEED, min(MAX_SPEED, speed))
        with self._hw_lock:
            self._next_motion_generation()
            self.is_moving_forward = False
            self.explore_mode = False
            if speed == 0:
                self._stop_motors()
                return True
            self._write_motion_state(action="moving_backward")
            self.log(f"BACKWARD at {speed}%")
            self._set_channel_targets_locked(-float(speed), -float(speed))

        if duration > 0:
            time.sleep(duration)
            self.stop()

        return True

    def turn_left(self, speed: int = None, angle: float = 90):
        """
        Turn left using MECANUM TANK STEERING
        Left side backward, Right side forward - rotates in place
        Mecanum wheels have angled rollers for smooth rotation
        """
        speed = 100 if speed is None else speed  # Full power for Mecanum
        speed = max(MIN_SPEED, min(MAX_SPEED, speed))

        # Mecanum wheels: duration scales with speed (slower = more time needed)
        # Base calibration: turn_duration_90deg seconds per 90° at 100% speed
        threshold = max(1, getattr(self, "min_motor_threshold", MIN_MOTOR_THRESHOLD))
        base_duration = (angle / 90.0) * getattr(self, "turn_duration_90deg", MECANUM_TURN_DURATION_90DEG)
        # Scale duration inversely with speed (100% = 1x, 50% = 2x time needed)
        duration = self._ramp_compensated_duration(speed, base_duration * (100.0 / max(speed, threshold)))

        with self._hw_lock:
            self._next_motion_generation()
            self.is_moving_forward = False
            self.explore_mode = False
            if speed == 0 or angle <= 0:
                self._stop_motors()
                return True
            self._write_motion_state(action="turning_left")
            self.log(f"TURN LEFT ~{angle}° at {speed}% duration:{duration:.2f}s")
            self._set_channel_targets_locked(float(speed), -float(speed))

        time.sleep(duration)
        self.stop()

        return True

    def turn_right(self, speed: int = None, angle: float = 90):
        """
        Turn right using MECANUM TANK STEERING
        Left side forward, Right side backward - rotates in place
        Mecanum wheels have angled rollers for smooth rotation
        """
        speed = 100 if speed is None else speed  # Full power for Mecanum
        speed = max(MIN_SPEED, min(MAX_SPEED, speed))

        # Mecanum wheels: duration scales with speed (slower = more time needed)
        # Base calibration: turn_duration_90deg seconds per 90° at 100% speed
        threshold = max(1, getattr(self, "min_motor_threshold", MIN_MOTOR_THRESHOLD))
        base_duration = (angle / 90.0) * getattr(self, "turn_duration_90deg", MECANUM_TURN_DURATION_90DEG)
        # Scale duration inversely with speed (100% = 1x, 50% = 2x time needed)
        duration = self._ramp_compensated_duration(speed, base_duration * (100.0 / max(speed, threshold)))

        with self._hw_lock:
            self._next_motion_generation()
            self.is_moving_forward = False
            self.explore_mode = False
            if speed == 0 or angle <= 0:
                self._stop_motors()
                return True
            self._write_motion_state(action="turning_right")
            self.log(f"TURN RIGHT ~{angle}° at {speed}% duration:{duration:.2f}s")
            self._set_channel_targets_locked(-float(speed), float(speed))

        time.sleep(duration)
        self.stop()

        return True
    
    
    def test_motors(self):
        """Test all motor movements"""
        self.log("=== MOTOR TEST SEQUENCE ===")
        
        self.log("Test 1: Forward 2 seconds")
        self.move_forward(speed=50, duration=2)
        time.sleep(1)
        
        self.log("Test 2: Backward 2 seconds")
        self.move_backward(speed=50, duration=2)
        time.sleep(1)
        
        self.log("Test 3: Turn left 90°")
        self.turn_left(speed=50, angle=90)
        time.sleep(1)
        
        self.log("Test 4: Turn right 90°")
        self.turn_right(speed=50, angle=90)
        time.sleep(1)
        
        self.log("=== TEST COMPLETE ===")
    
    
    @staticmethod
    def _parse_finite_number(value, name, minimum=None, maximum=None):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"Invalid {name}: must be a number")
        num = float(value)
        if not math.isfinite(num):
            raise ValueError(f"Invalid {name}: must be finite")
        if minimum is not None and num < minimum:
            raise ValueError(f"Invalid {name}: must be >= {minimum}")
        if maximum is not None and num > maximum:
            raise ValueError(f"Invalid {name}: must be <= {maximum}")
        return num

    def handle_command(self, command_str: str) -> Dict:
        """
        Handle incoming socket commands (JSON format)
        Returns response dictionary
        """
        try:
            command = json.loads(command_str)
            if not isinstance(command, dict):
                return {"status": "error", "message": "Command must be a JSON object"}
            action = command.get("action", "")

            if action == "move_forward":
                raw_speed = command.get("speed")
                speed = self.current_speed if raw_speed is None else int(round(self._parse_finite_number(raw_speed, "speed", 0, 100)))
                duration = self._parse_finite_number(command.get("duration", 0), "duration", 0.0, 60.0)
                success = self.start_move_forward(speed, duration)
                return {"status": "ok" if success else "blocked", "action": action, "async": True}

            elif action == "move_backward":
                raw_speed = command.get("speed")
                speed = self.current_speed if raw_speed is None else int(round(self._parse_finite_number(raw_speed, "speed", 0, 100)))
                duration = self._parse_finite_number(command.get("duration", 0), "duration", 0.0, 60.0)
                self.start_move_backward(speed, duration)
                return {"status": "ok", "action": action, "async": True}

            elif action == "turn_left":
                raw_speed = command.get("speed")
                speed = 100 if raw_speed is None else int(round(self._parse_finite_number(raw_speed, "speed", 0, 100)))
                angle = self._parse_finite_number(command.get("angle", 90), "angle", 1.0, 720.0)
                self.start_turn_left(speed, angle)
                return {"status": "ok", "action": action, "async": True}

            elif action == "turn_right":
                raw_speed = command.get("speed")
                speed = 100 if raw_speed is None else int(round(self._parse_finite_number(raw_speed, "speed", 0, 100)))
                angle = self._parse_finite_number(command.get("angle", 90), "angle", 1.0, 720.0)
                self.start_turn_right(speed, angle)
                return {"status": "ok", "action": action, "async": True}

            elif action == "hold_drive":
                direction = str(command.get("direction", "")).strip().lower()
                raw_speed = command.get("speed")
                speed = self.current_speed if raw_speed is None else int(round(self._parse_finite_number(raw_speed, "speed", 0, 100)))
                ttl = self._parse_finite_number(command.get("ttl", 0.55), "ttl", 0.2, 1.0)
                success = self.start_hold_drive(direction, speed, ttl)
                return {
                    "status": "ok" if success else "blocked",
                    "action": "hold_drive",
                    "direction": direction,
                    "ttl": ttl,
                    "async": True,
                }

            elif action == "drive_twist":
                linear = self._parse_finite_number(command.get("linear", 0.0), "linear", -1.0, 1.0)
                angular = self._parse_finite_number(command.get("angular", 0.0), "angular", -1.0, 1.0)
                ttl = self._parse_finite_number(command.get("ttl", 0.55), "ttl", 0.2, 1.0)
                success = self.start_drive_twist(linear, angular, ttl)
                return {
                    "status": "ok" if success else "blocked",
                    "action": "drive_twist",
                    "linear": round(linear, 3),
                    "angular": round(angular, 3),
                    "ttl": ttl,
                    "async": True,
                }

            elif action == "set_visual_hint":
                return self.set_visual_hint(
                    steer=command.get("steer", 0.0),
                    speed_scale=command.get("speed_scale", 1.0),
                    blocked=command.get("blocked", False),
                    ttl=command.get("ttl", 0.6),
                    stalled=command.get("stalled", False),
                )

            elif action == "stop":
                self.stop()
                return {"status": "ok", "action": "stop"}

            elif action == "get_distance":
                # Return latest cached dual sensor distances (avoids GPIO race with monitor loop)
                left, right = self.get_latest_distances()
                return {
                    "status": "ok",
                    "distance_cm": min(left, right),
                    "distance_left_cm": left,
                    "distance_right_cm": right
                }

            elif action == "get_sensors":
                # Dedicated command for dual sensor readings
                left, right = self.get_latest_distances()
                threshold = getattr(self, "obstacle_distance_cm", OBSTACLE_DISTANCE_CM)
                return {
                    "status": "ok",
                    "left_cm": left,
                    "right_cm": right,
                    "obstacle_left": left < threshold,
                    "obstacle_right": right < threshold
                }

            elif action == "test_motors":
                self.test_motors()
                return {"status": "ok", "action": "test"}

            elif action == "set_obstacle_behavior":
                # Set obstacle avoidance behavior mode
                behavior = command.get("behavior", "")
                valid_behaviors = [OBSTACLE_BEHAVIOR_STOP, OBSTACLE_BEHAVIOR_BACKUP, OBSTACLE_BEHAVIOR_AVOID]
                if behavior in valid_behaviors:
                    self.obstacle_behavior = behavior
                    self.log(f"Obstacle behavior set to: {behavior}")
                    return {"status": "ok", "behavior": behavior}
                else:
                    return {"status": "error", "message": f"Invalid behavior. Use: {valid_behaviors}"}

            elif action == "get_obstacle_behavior":
                return {"status": "ok", "behavior": self.obstacle_behavior}

            elif action == "explore_start":
                # Start exploration mode: continuous forward with auto-resume after avoidance
                if self.obstacle_detected:
                    return {"status": "blocked", "message": "Cannot start exploring - obstacle detected"}

                with self._hw_lock:
                    self._invalidate_motion_generation()
                    self.obstacle_behavior = OBSTACLE_BEHAVIOR_AVOID  # Ensure full avoidance
                    self.explore_mode = True
                    self.clear_visual_hint()
                self.log("EXPLORE MODE: Started")
                self.start_move_forward(speed=50, duration=0)  # Start continuous forward
                return {"status": "ok", "action": "explore_start", "message": "Exploration started"}
            
            elif action == "explore_stop":
                # Stop exploration mode
                self.explore_mode = False
                self.stop()
                self.log("EXPLORE MODE: Stopped")
                return {"status": "ok", "action": "explore_stop", "message": "Exploration stopped"}
            
            elif action == "get_status":
                # Get full motor controller status with latest cached dual sensor readings
                left, right = self.get_latest_distances()
                return {
                    "status": "ok",
                    "distance_cm": min(left, right),
                    "distance_left_cm": left,
                    "distance_right_cm": right,
                    "obstacle_detected": self.obstacle_detected,
                    "obstacle_left": self.obstacle_left,
                    "obstacle_right": self.obstacle_right,
                    "obstacle_behavior": self.obstacle_behavior,
                    "is_moving_forward": self.is_moving_forward,
                    "avoidance_in_progress": self.avoidance_in_progress,
                    "explore_mode": self.explore_mode,
                    "pwm_freq_hz": self.pwm_freq_hz,
                    "min_motor_threshold": self.min_motor_threshold,
                    "ramp_rate_pct_per_s": self.ramp_rate_pct_per_s,
                    "apf_enabled": self.apf_enabled,
                    "caution_distance_cm": self.caution_distance_cm,
                    "visual_hint_active": self._get_active_visual_hint() is not None,
                }
            
            else:
                return {"status": "error", "message": f"Unknown action: {action}"}
        
        except json.JSONDecodeError:
            return {"status": "error", "message": "Invalid JSON"}
        except Exception as e:
            return {"status": "error", "message": str(e)}
    
    
    def socket_handler(self, conn):
        """Handle individual socket connection"""
        try:
            conn.settimeout(2.0)
            data = conn.recv(1024).decode('utf-8')
            if data:
                response = self.handle_command(data)
                conn.sendall(json.dumps(response).encode('utf-8'))
        except Exception as e:
            self.log(f"Socket handler error: {e}", "ERROR")
        finally:
            conn.close()
    
    
    def socket_server_loop(self):
        """Background thread for Unix socket server"""
        
        # Remove old socket if exists
        os.makedirs(os.path.dirname(MOTOR_SOCKET) or ".", mode=0o755, exist_ok=True)
        if os.path.exists(MOTOR_SOCKET):
            os.remove(MOTOR_SOCKET)
        
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.bind(MOTOR_SOCKET)
        os.chmod(MOTOR_SOCKET, 0o660)
        sock.listen(5)
        
        self.log(f"Socket server listening on {MOTOR_SOCKET}")
        
        while self.running:
            try:
                sock.settimeout(1.0)  # Check running flag periodically
                try:
                    conn, _ = sock.accept()
                    # Handle in separate thread to stay responsive
                    threading.Thread(
                        target=self.socket_handler,
                        args=(conn,),
                        daemon=True
                    ).start()
                except socket.timeout:
                    continue
            except Exception as e:
                self.log(f"Socket server error: {e}", "ERROR")
                time.sleep(1)
        
        sock.close()
        if os.path.exists(MOTOR_SOCKET):
            os.remove(MOTOR_SOCKET)
        
        self.log("Socket server stopped")
    
    
    def start(self):
        """Start motor control service"""
        self.log("Starting motor control service...")
        self.running = True
        
        # Start 30Hz ramped actuator loop (when slew rate > 0)
        if self.ramp_rate_pct_per_s > 0.0:
            self.control_thread = threading.Thread(
                target=self._control_loop,
                daemon=True,
                name="MotorControlLoop"
            )
            self.control_thread.start()

        # Start obstacle monitoring thread
        self.sensor_thread = threading.Thread(
            target=self.obstacle_monitoring_loop,
            daemon=True,
            name="ObstacleMonitor"
        )
        self.sensor_thread.start()
        
        # Start socket server thread
        self.socket_thread = threading.Thread(
            target=self.socket_server_loop,
            daemon=True,
            name="SocketServer"
        )
        self.socket_thread.start()
        
        self.log("Motor control service started")
    
    
    def shutdown(self):
        """Shutdown motor control service"""
        self.log("Shutting down motor control service...")
        self.running = False
        
        # Stop motors
        self.stop()
        
        # Wait for threads
        if self.control_thread and self.control_thread.is_alive():
            self.control_thread.join(timeout=2)

        if self.sensor_thread and self.sensor_thread.is_alive():
            self.sensor_thread.join(timeout=2)
        
        if self.socket_thread and self.socket_thread.is_alive():
            self.socket_thread.join(timeout=2)
        
        # Release GPIO
        try:
            if hasattr(self, 'gpio_request'):
                self.gpio_request.release()
        except Exception:
            pass
        
        # Release PCA9685 I2C bus
        try:
            if hasattr(self, 'pca') and hasattr(self.pca, 'bus'):
                self.pca.bus.close()
        except Exception:
            pass
        
        self.log("Motor control service stopped")


# ============================================================================
# MAIN
# ============================================================================

_shutdown_requested = threading.Event()


def signal_handler(sig, frame):
    """Signal main loop to shut down safely without taking locks in signal context."""
    _shutdown_requested.set()


if __name__ == "__main__":
    
    # Register signal handler
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    # Parse command line arguments
    if len(sys.argv) > 1 and sys.argv[1] == "--demo":
        # Demo mode: run test sequence
        controller = MotorController()
        print("\n=== MOTOR DEMO MODE ===\n")
        
        print("Testing sensor...")
        distance = controller.read_distance()
        print(f"Current distance: {distance:.1f}cm\n")
        
        input("Press Enter to run motor test sequence (or Ctrl+C to exit)...")
        controller.test_motors()
        
        controller.shutdown()
        
    else:
        # Service mode: run continuously
        print("╔═══════════════════════════════════════════════════════════╗")
        print("║        Shatrox Motor Control Service                     ║")
        print("║        Waveshare Motor Driver HAT + HC-SR04-P            ║")
        print("╚═══════════════════════════════════════════════════════════╝")
        print()
        
        controller = MotorController()
        controller.start()
        
        # Keep main thread alive until signal arrives
        try:
            while not _shutdown_requested.wait(0.5):
                pass
        except KeyboardInterrupt:
            pass
        finally:
            controller.shutdown()
