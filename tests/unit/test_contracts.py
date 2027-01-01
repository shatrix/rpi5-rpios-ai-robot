"""Static architecture, IPC schema, setup-state, and public-repo privacy contracts."""

import configparser
import os
import re
import struct
import subprocess
from pathlib import Path

import robot_ipc

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def test_gpio_pin_safety_and_no_conflicts(buttons_module, motor_module):
    button_pins = set(buttons_module.BUTTON_MAP.keys())
    sensor_pins = {
        motor_module.SENSOR_LEFT_TRIGGER_PIN,
        motor_module.SENSOR_LEFT_ECHO_PIN,
        motor_module.SENSOR_RIGHT_TRIGGER_PIN,
        motor_module.SENSOR_RIGHT_ECHO_PIN,
    }
    reserved_display_i2c = {2, 3, 7, 8, 9, 10, 11, 17, 18, 24, 25}

    all_used = button_pins | sensor_pins
    # GPIO 4 causes phantom ADS7846 touch events and is strictly forbidden
    assert 4 not in all_used
    assert button_pins.isdisjoint(sensor_pins)
    assert all_used.isdisjoint(reserved_display_i2c)


def test_config_ini_required_sections_and_keys():
    cfg = configparser.ConfigParser()
    cfg.read(REPO_ROOT / "config" / "ai-chatbot.ini")

    required = {
        "llm": {"backend", "think", "num_ctx", "keep_alive", "max_tokens"},
        "llamacpp": {"server_url", "model_name", "timeout"},
        "ollama": {"ollama_host", "network_timeout"},
        "camera": {
            "enable",
            "vision_resolution",
            "nav_vision_resolution",
            "nav_capture_timeout_ms",
            "nav_jpeg_quality",
            "nav_immediate_capture",
            "hub_enabled",
            "hub_idle_timeout",
            "hub_fps",
            "rotation_180",
        },
        "fillers": {"enabled", "initial_delay", "repeat_min", "repeat_max", "max_count", "cache_dir", "phrases"},
        "wake_word": {"enabled", "model_path", "threshold"},
        "audio": {"speaker_device"},
        "behavior": {"chat_history_timeout"},
        "diagnostics": {
            "enabled",
            "confidence_threshold",
            "temp_warn_c",
            "temp_critical_c",
            "mem_warn_mb",
            "storage_warn_percent",
            "storage_critical_percent",
            "internet_probe_host",
            "internet_probe_port",
            "internet_probe_timeout",
            "pmic_min_voltage",
            "llama_health_url",
        },
        "web_search": {
            "enabled",
            "endpoint",
            "api_key_file",
            "default_location",
            "default_country",
            "temperature_unit",
            "timeout",
            "max_results",
            "max_query_chars",
            "max_title_chars",
            "max_snippet_chars",
            "max_response_bytes",
            "cache_ttl_seconds",
            "cache_max_entries",
            "auto_search",
            "summary_max_tokens",
        },
        "repeat_command": {"enabled", "max_chars"},
        "api": {
            "enabled",
            "host",
            "port",
            "robot_name",
            "token_file",
            "tls_cert_file",
            "tls_key_file",
            "server_id_file",
            "token_store_file",
            "pairing_ttl_seconds",
            "pairing_max_attempts",
            "pairing_rate_limit",
            "pairing_rate_window_seconds",
            "stream_profile",
        },
        "stop_control": {
            "voice_stop_enabled",
            "stop_phrases",
            "stop_listener_cooldown",
            "clap_stop_enabled",
            "clap_min_rms",
            "clap_noise_factor",
            "clap_rise_factor",
            "clap_high_ratio_min",
            "clap_min_gap_ms",
            "clap_max_gap_ms",
            "clap_cooldown_ms",
        },
        "visual_explore": {
            "enabled",
            "model_path",
            "input_width",
            "input_height",
            "num_threads",
            "target_fps",
            "ema_alpha",
            "caution_ratio",
            "block_ratio",
            "block_confirm_frames",
            "steer_gain",
            "deadband",
            "max_steer_delta",
            "hint_ttl_s",
            "stall_mad_threshold",
            "stall_seconds",
        },
    }
    for section, keys in required.items():
        assert cfg.has_section(section), f"Missing section [{section}]"
        for key in keys:
            assert cfg.has_option(section, key), f"Missing key {section}.{key}"


def test_phase1_verified_runtime_defaults_contract():
    cfg = configparser.ConfigParser()
    cfg.read(REPO_ROOT / "config" / "ai-chatbot.ini")

    assert cfg.get("wake_word", "threshold").strip() == "0.5"
    assert cfg.get("wake_word", "audio_auto_gain").strip() == "0"
    assert cfg.get("wake_word", "audio_noise_suppression").strip() == "0"
    assert "at most two short spoken sentences total" in cfg.get("llm", "system_prompt")
    assert "Shatrox" in cfg.get("llm", "system_prompt")
    assert "SHATROX" not in cfg.get("llm", "system_prompt")

    service = (REPO_ROOT / "services" / "llama-server.service").read_text(encoding="utf-8")
    assert "--cache-ram 0" in service
    assert "--cache-reuse" not in service

    sysctl_conf = (REPO_ROOT / "configs" / "sysctl-ai-robot.conf").read_text(encoding="utf-8")
    assert "vm.swappiness = 10" in sysctl_conf

    step08 = (REPO_ROOT / "scripts" / "08-install-services.sh").read_text(encoding="utf-8")
    assert "configs/sysctl-ai-robot.conf" in step08
    assert "scripts-helpers/record-human-corpus" in step08


def test_setup_config_migration_aligns_phase1_defaults(tmp_path):
    script = (REPO_ROOT / "scripts" / "08-install-services.sh").read_text(encoding="utf-8")
    m = re.search(
        r"python3 - \"\$SCRIPT_DIR/config/ai-chatbot\.ini\" /etc/ai-chatbot/config\.ini << 'PYEOF'\n(.*?)\nPYEOF",
        script,
        re.S,
    )
    assert m, "Could not locate inline config migration in step 08"

    default_cfg = configparser.ConfigParser()
    default_cfg.read(REPO_ROOT / "config" / "ai-chatbot.ini")
    old = configparser.ConfigParser()
    old.read_dict({section: dict(default_cfg.items(section)) for section in default_cfg.sections()})
    old.set("wake_word", "threshold", "0.3")
    old.set("wake_word", "audio_auto_gain", "15")
    old.set("wake_word", "audio_noise_suppression", "2")
    old.set(
        "llm",
        "system_prompt",
        "You are Jarvis, SHATROX, a friendly home robot assistant. Reply in at most two short spoken sentences total. Put the answer first. Use plain speech with no markdown, lists, links, emojis, or extra questions. Never add an offer to help or a closing question.",
    )
    target = tmp_path / "target.ini"
    with target.open("w", encoding="utf-8") as f:
        old.write(f)

    res = subprocess.run(
        ["python3", "-", str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(target)],
        input=m.group(1),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    migrated = configparser.ConfigParser()
    migrated.read(target)
    assert migrated.get("wake_word", "threshold").strip() == "0.5"
    assert migrated.get("wake_word", "audio_auto_gain").strip() == "0"
    assert migrated.get("wake_word", "audio_noise_suppression").strip() == "0"
    assert migrated.get("llm", "system_prompt") == default_cfg.get("llm", "system_prompt")


def test_pulse_diagnostics_config_migration_and_install_contract(tmp_path):
    script = (REPO_ROOT / "scripts" / "08-install-services.sh").read_text(encoding="utf-8")
    assert "python/system_diagnostics.py" in script
    assert "/usr/local/bin/system_diagnostics.py" in script

    m = re.search(
        r"python3 - \"\$SCRIPT_DIR/config/ai-chatbot\.ini\" /etc/ai-chatbot/config\.ini << 'PYEOF'\n(.*?)\nPYEOF",
        script,
        re.S,
    )
    assert m, "Could not locate inline config migration in step 08"

    default_cfg = configparser.ConfigParser()
    default_cfg.read(REPO_ROOT / "config" / "ai-chatbot.ini")
    old = configparser.ConfigParser()
    old.read_dict({section: dict(default_cfg.items(section)) for section in default_cfg.sections()})
    old.remove_section("diagnostics")
    target = tmp_path / "target.ini"
    with target.open("w", encoding="utf-8") as f:
        old.write(f)

    res = subprocess.run(
        ["python3", "-", str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(target)],
        input=m.group(1),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    migrated = configparser.ConfigParser()
    migrated.read(target)
    assert migrated.has_section("diagnostics")
    assert migrated.get("diagnostics", "enabled").strip() == "true"
    assert migrated.get("diagnostics", "confidence_threshold").strip() == "0.75"
    assert migrated.get("diagnostics", "storage_warn_percent").strip() == "85"
    assert migrated.get("diagnostics", "storage_critical_percent").strip() == "90"
    assert migrated.get("diagnostics", "internet_probe_host").strip() == "1.1.1.1"
    assert migrated.get("diagnostics", "internet_probe_port").strip() == "443"

    # Existing explicit rollback choice is preserved across migration reruns.
    migrated.set("diagnostics", "enabled", "false")
    with target.open("w", encoding="utf-8") as f:
        migrated.write(f)
    res2 = subprocess.run(
        ["python3", "-", str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(target)],
        input=m.group(1),
        capture_output=True,
        text=True,
    )
    assert res2.returncode == 0, res2.stderr
    rerun = configparser.ConfigParser()
    rerun.read(target)
    assert rerun.get("diagnostics", "enabled").strip() == "false"


def test_phase3_web_search_config_migration_and_install_contract(tmp_path):
    script = (REPO_ROOT / "scripts" / "08-install-services.sh").read_text(encoding="utf-8")
    assert "python/web_search.py" in script
    assert "/usr/local/bin/web_search.py" in script

    m = re.search(
        r"python3 - \"\$SCRIPT_DIR/config/ai-chatbot\.ini\" /etc/ai-chatbot/config\.ini << 'PYEOF'\n(.*?)\nPYEOF",
        script,
        re.S,
    )
    assert m, "Could not locate inline config migration in step 08"

    default_cfg = configparser.ConfigParser()
    default_cfg.read(REPO_ROOT / "config" / "ai-chatbot.ini")
    old = configparser.ConfigParser()
    old.read_dict({section: dict(default_cfg.items(section)) for section in default_cfg.sections()})
    old.remove_section("web_search")
    target = tmp_path / "target.ini"
    with target.open("w", encoding="utf-8") as f:
        old.write(f)

    res = subprocess.run(
        ["python3", "-", str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(target)],
        input=m.group(1),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    migrated = configparser.ConfigParser()
    migrated.read(target)
    assert migrated.has_section("web_search")
    assert migrated.get("web_search", "enabled").strip() == "true"
    assert migrated.get("web_search", "api_key_file").strip() == "/etc/ai-chatbot/secrets.env"
    assert migrated.get("web_search", "default_location").strip() == ""
    assert migrated.get("web_search", "default_country").strip() == ""
    assert migrated.get("web_search", "temperature_unit").strip() == "celsius"
    assert migrated.get("web_search", "endpoint").strip() == (
        "https://api.search.brave.com/res/v1/web/search"
    )
    assert migrated.get("web_search", "max_results").strip() == "3"
    assert migrated.get("web_search", "auto_search").strip() == "true"
    assert migrated.get("web_search", "cache_ttl_seconds").strip() == "300"

    # Existing explicit rollback choice is preserved across migration reruns.
    migrated.set("web_search", "enabled", "false")
    with target.open("w", encoding="utf-8") as f:
        migrated.write(f)
    res2 = subprocess.run(
        ["python3", "-", str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(target)],
        input=m.group(1),
        capture_output=True,
        text=True,
    )
    assert res2.returncode == 0, res2.stderr
    rerun = configparser.ConfigParser()
    rerun.read(target)
    assert rerun.get("web_search", "enabled").strip() == "false"


def test_vision_nav_config_defaults_and_migration_contract(tmp_path):
    script = (REPO_ROOT / "scripts" / "08-install-services.sh").read_text(encoding="utf-8")
    assert "camera.nav_vision_resolution" in script

    m = re.search(
        r"python3 - \"\$SCRIPT_DIR/config/ai-chatbot\.ini\" /etc/ai-chatbot/config\.ini << 'PYEOF'\n(.*?)\nPYEOF",
        script,
        re.S,
    )
    assert m, "Could not locate inline config migration in step 08"

    default_cfg = configparser.ConfigParser()
    default_cfg.read(REPO_ROOT / "config" / "ai-chatbot.ini")
    assert default_cfg.get("camera", "nav_vision_resolution") == "224x168"
    assert default_cfg.get("camera", "nav_capture_timeout_ms") == "50"
    assert default_cfg.get("camera", "nav_jpeg_quality") == "75"
    assert default_cfg.get("camera", "nav_immediate_capture") == "true"

    old = configparser.ConfigParser()
    old.read_dict({section: dict(default_cfg.items(section)) for section in default_cfg.sections()})
    old.set("camera", "nav_vision_resolution", "280x210")
    old.remove_option("camera", "nav_capture_timeout_ms")
    old.remove_option("camera", "nav_jpeg_quality")
    old.remove_option("camera", "nav_immediate_capture")
    target = tmp_path / "target.ini"
    with target.open("w", encoding="utf-8") as f:
        old.write(f)

    res = subprocess.run(
        ["python3", "-", str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(target)],
        input=m.group(1),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    migrated = configparser.ConfigParser()
    migrated.read(target)
    assert migrated.get("camera", "nav_vision_resolution") == "224x168"
    assert migrated.get("camera", "nav_capture_timeout_ms") == "50"
    assert migrated.get("camera", "nav_jpeg_quality") == "75"
    assert migrated.get("camera", "nav_immediate_capture") == "true"

    migrated.set("camera", "nav_vision_resolution", "320x240")
    with target.open("w", encoding="utf-8") as f:
        migrated.write(f)
    res2 = subprocess.run(
        ["python3", "-", str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(target)],
        input=m.group(1),
        capture_output=True,
        text=True,
    )
    assert res2.returncode == 0, res2.stderr
    rerun = configparser.ConfigParser()
    rerun.read(target)
    assert rerun.get("camera", "nav_vision_resolution") == "320x240"

    # Explicit user rollback to 280x210 after nav keys exist must be preserved.
    rerun.set("camera", "nav_vision_resolution", "280x210")
    rerun.set("camera", "nav_immediate_capture", "false")
    with target.open("w", encoding="utf-8") as f:
        rerun.write(f)
    res3 = subprocess.run(
        ["python3", "-", str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(target)],
        input=m.group(1),
        capture_output=True,
        text=True,
    )
    assert res3.returncode == 0, res3.stderr
    rollback = configparser.ConfigParser()
    rollback.read(target)
    assert rollback.get("camera", "nav_vision_resolution") == "280x210"
    assert rollback.get("camera", "nav_immediate_capture") == "false"


def test_verify_robot_camera_lease_call_matches_signature():
    import inspect
    import camera_lease

    script = (REPO_ROOT / "scripts-helpers" / "verify-robot.sh").read_text(encoding="utf-8")
    m = re.search(r"camera_lease\.camera_capture_slot\((.*?)\)", script, re.S)
    assert m, "verify-robot.sh must call camera_lease.camera_capture_slot"
    passed_kwargs = re.findall(r"(\w+)\s*=", m.group(1))
    valid_params = set(inspect.signature(camera_lease.camera_capture_slot).parameters.keys())
    for kw in passed_kwargs:
        assert kw in valid_params, f"Invalid kwarg {kw!r} passed to camera_capture_slot"
    assert "except ImportError:" in script
    assert "with slot_ctx as acquired:" in script


def test_repeat_command_config_migration_and_install_contract(tmp_path):
    script = (REPO_ROOT / "scripts" / "08-install-services.sh").read_text(encoding="utf-8")
    assert "python/repeat_command.py" in script
    assert "/usr/local/bin/repeat_command.py" in script

    m = re.search(
        r"python3 - \"\$SCRIPT_DIR/config/ai-chatbot\.ini\" /etc/ai-chatbot/config\.ini << 'PYEOF'\n(.*?)\nPYEOF",
        script,
        re.S,
    )
    assert m, "Could not locate inline config migration in step 08"

    default_cfg = configparser.ConfigParser()
    default_cfg.read(REPO_ROOT / "config" / "ai-chatbot.ini")
    old = configparser.ConfigParser()
    old.read_dict({section: dict(default_cfg.items(section)) for section in default_cfg.sections()})
    old.remove_section("repeat_command")
    target = tmp_path / "target.ini"
    with target.open("w", encoding="utf-8") as f:
        old.write(f)

    res = subprocess.run(
        ["python3", "-", str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(target)],
        input=m.group(1),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    migrated = configparser.ConfigParser()
    migrated.read(target)
    assert migrated.has_section("repeat_command")
    assert migrated.get("repeat_command", "enabled").strip() == "true"
    assert migrated.get("repeat_command", "max_chars").strip() == "400"

    migrated.set("repeat_command", "enabled", "false")
    with target.open("w", encoding="utf-8") as f:
        migrated.write(f)
    res2 = subprocess.run(
        ["python3", "-", str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(target)],
        input=m.group(1),
        capture_output=True,
        text=True,
    )
    assert res2.returncode == 0, res2.stderr
    rerun = configparser.ConfigParser()
    rerun.read(target)
    assert rerun.get("repeat_command", "enabled").strip() == "false"


def test_brand_assets_readme_header_and_boot_badge_contract():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "brand/logo/shatrox-logo-tagline-dark.svg" in readme
    assert "brand/logo/shatrox-logo-tagline-light.svg" in readme
    assert "prefers-color-scheme: dark" in readme
    assert "prefers-color-scheme: light" in readme
    assert "brand/brand-sheet.png" in readme
    assert "brand/README.md" in readme
    assert "SHATROX" not in readme

    required = [
        "brand/README.md",
        "brand/brand-sheet.png",
        "brand/brand-sheet.pdf",
        "brand/logo/shatrox-logo-dark.svg",
        "brand/logo/shatrox-logo-light.svg",
        "brand/logo/shatrox-logo-tagline-dark.svg",
        "brand/logo/shatrox-logo-tagline-light.svg",
        "brand/logo/shatrox-logo-mono-white.svg",
        "brand/logo/shatrox-logo-mono-black.svg",
        "brand/logo/shatrox-mark-dark.svg",
        "brand/logo/shatrox-mark-light.svg",
        "brand/logo/shatrox-app-icon.svg",
        "brand/logo/shatrox-app-icon-512.png",
        "brand/src/fonts/OFL-Sora.txt",
        "brand/src/fonts/OFL-IBMPlexMono.txt",
        "brand/src/build_brand.py",
    ]
    for rel in required:
        assert (REPO_ROOT / rel).is_file(), f"Missing brand asset: {rel}"

    for svg in sorted((REPO_ROOT / "brand" / "logo").glob("*.svg")):
        svg_text = svg.read_text(encoding="utf-8")
        assert "<text" not in svg_text, f"Brand SVG must be outlined: {svg.name}"
        assert "<image" not in svg_text, f"Brand SVG must not embed raster images: {svg.name}"

    step08 = (REPO_ROOT / "scripts" / "08-install-services.sh").read_text(encoding="utf-8")
    assert "brand/logo/shatrox-app-icon-512.png" in step08
    assert "/usr/share/shatrox/brand/shatrox-app-icon-512.png" in step08

    qml = (REPO_ROOT / "qml" / "shatrox-display.qml").read_text(encoding="utf-8")
    assert 'title: "Shatrox"' in qml
    assert "file:///usr/share/shatrox/brand/shatrox-app-icon-512.png" in qml
    assert "brandSplashTimer" in qml
    assert "SHATROX" not in qml


def test_systemd_execstart_targets_installed_by_setup_scripts():
    step08 = (REPO_ROOT / "scripts" / "08-install-services.sh").read_text(encoding="utf-8")
    step04 = (REPO_ROOT / "scripts" / "04-ollama-setup.sh").read_text(encoding="utf-8")
    combined = step08 + "\n" + step04

    for svc_file in sorted((REPO_ROOT / "services").glob("*.service")):
        raw = svc_file.read_text(encoding="utf-8")
        # Unfold systemd line continuations
        unfolded = re.sub(r"\\\n\s*", " ", raw)
        m = re.search(r"^ExecStart=(.+)$", unfolded, re.MULTILINE)
        assert m, f"No ExecStart in {svc_file.name}"
        tokens = m.group(1).strip().split()
        target = tokens[1] if tokens[0].endswith("python3") else tokens[0]
        assert target in combined, f"ExecStart target {target} ({svc_file.name}) not installed by step 04/08"


def test_stop_control_module_installed_by_step_08():
    step08 = (REPO_ROOT / "scripts" / "08-install-services.sh").read_text(encoding="utf-8")
    assert "python/stop_control.py" in step08
    assert "/usr/local/bin/stop_control.py" in step08


def test_camera_hub_installed_and_migration_preserves_rollback(tmp_path):
    step08 = (REPO_ROOT / "scripts" / "08-install-services.sh").read_text(encoding="utf-8")
    assert "python/camera_hub.py" in step08
    assert "/usr/local/bin/camera_hub.py" in step08
    assert "services/shatrox-camera.service" in step08

    m = re.search(
        r"python3 - \"\$SCRIPT_DIR/config/ai-chatbot\.ini\" /etc/ai-chatbot/config\.ini << 'PYEOF'\n(.*?)\nPYEOF",
        step08,
        re.S,
    )
    assert m, "Could not locate inline config migration in step 08"

    default_cfg = configparser.ConfigParser()
    default_cfg.read(REPO_ROOT / "config" / "ai-chatbot.ini")
    old = configparser.ConfigParser()
    old.read_dict({section: dict(default_cfg.items(section)) for section in default_cfg.sections()})
    old.remove_option("camera", "hub_enabled")
    old.remove_option("camera", "hub_idle_timeout")
    old.remove_option("camera", "hub_fps")
    old.remove_option("camera", "rotation_180")
    target = tmp_path / "target.ini"
    with target.open("w", encoding="utf-8") as f:
        old.write(f)

    res = subprocess.run(
        ["python3", "-", str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(target)],
        input=m.group(1),
        capture_output=True,
        text=True,
        check=True,
    )
    assert "camera.hub_enabled" in res.stdout
    assert "camera.rotation_180" in res.stdout

    # Explicit rollbacks must survive rerun
    migrated = configparser.ConfigParser()
    migrated.read(target)
    assert migrated.getboolean("camera", "hub_enabled") is True
    assert migrated.getboolean("camera", "rotation_180") is False
    migrated.set("camera", "hub_enabled", "false")
    migrated.set("camera", "rotation_180", "true")
    with target.open("w", encoding="utf-8") as f:
        migrated.write(f)

    subprocess.run(
        ["python3", "-", str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(target)],
        input=m.group(1),
        capture_output=True,
        text=True,
        check=True,
    )
    after = configparser.ConfigParser()
    after.read(target)
    assert after.getboolean("camera", "hub_enabled") is False
    assert after.getboolean("camera", "rotation_180") is True


def test_remote_api_config_migration_preserves_explicit_false(tmp_path):
    script = (REPO_ROOT / "scripts" / "08-install-services.sh").read_text(encoding="utf-8")
    m = re.search(
        r"python3 - \"\$SCRIPT_DIR/config/ai-chatbot\.ini\" /etc/ai-chatbot/config\.ini << 'PYEOF'\n(.*?)\nPYEOF",
        script,
        re.S,
    )
    assert m, "Could not locate inline config migration in step 08"

    default_cfg = configparser.ConfigParser()
    default_cfg.read(REPO_ROOT / "config" / "ai-chatbot.ini")
    old = configparser.ConfigParser()
    old.read_dict({section: dict(default_cfg.items(section)) for section in default_cfg.sections()})
    old.remove_section("api")
    target = tmp_path / "target.ini"
    with target.open("w", encoding="utf-8") as f:
        old.write(f)

    res = subprocess.run(
        ["python3", "-", str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(target)],
        input=m.group(1),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    migrated = configparser.ConfigParser()
    migrated.read(target)
    assert migrated.has_section("api")
    assert migrated.get("api", "enabled").strip() == "true"
    assert migrated.get("api", "host").strip() == "0.0.0.0"
    assert migrated.get("api", "port").strip() == "8081"
    assert migrated.get("api", "tls_cert_file").strip() == "/etc/ai-chatbot/api-tls/cert.pem"
    assert migrated.get("api", "tls_key_file").strip() == "/etc/ai-chatbot/api-tls/key.pem"
    assert migrated.get("api", "token_store_file").strip() == "/etc/ai-chatbot/api_tokens.json"
    assert migrated.get("api", "pairing_ttl_seconds").strip() == "120"
    assert migrated.get("api", "stream_profile").strip() == "medium"

    migrated.set("api", "enabled", "false")
    with target.open("w", encoding="utf-8") as f:
        migrated.write(f)
    res = subprocess.run(
        ["python3", "-", str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(target)],
        input=m.group(1),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    migrated.read(target)
    assert migrated.get("api", "enabled").strip() == "false"


def test_remote_api_module_installed_by_step_08():
    step08 = (REPO_ROOT / "scripts" / "08-install-services.sh").read_text(encoding="utf-8")
    assert "python/robot_api.py" in step08
    assert "/usr/local/bin/robot_api.py" in step08
    assert "python/camera_lease.py" in step08
    assert "/usr/local/bin/camera_lease.py" in step08
    assert "qrcode" in step08
    assert "zeroconf" in step08
    assert "robot_api.py --init" in step08


def test_qml_ipc_paths_match_runtime_dir_and_writers():
    qml = (REPO_ROOT / "qml" / "shatrox-display.qml").read_text(encoding="utf-8")
    props = re.findall(r'property string \w+File:\s*"([^"]+)"', qml)
    assert props, "Expected QML IPC file properties"

    allowed = {
        "/run/ai-robot/state.json",
        "/run/ai-robot/motion.json",
        "/run/ai-robot/qa-display.txt",
        "/run/ai-robot/touch-trigger",
        "/run/ai-robot/photo-trigger",
        "/run/ai-robot/latest-photo.jpg",
        "/run/ai-robot/pairing.json",
        "/run/ai-robot/pairing-qr.png",
        "/run/ai-robot/volume-status",
        "/sys/class/thermal/thermal_zone0/temp",
    }
    for path in props:
        assert path in allowed, f"Unexpected QML file path: {path}"
        assert not path.startswith("/tmp/"), f"Legacy /tmp path left in QML: {path}"


def test_qml_display_rotation_contract():
    qml = (REPO_ROOT / "qml" / "shatrox-display.qml").read_text(encoding="utf-8")
    assert "readonly property int displayRotation: 180" in qml
    assert "root.contentItem.rotation = root.displayRotation" in qml
    assert "root.contentItem.transformOrigin = Item.Center" in qml

    display_start = (REPO_ROOT / "qml" / "shatrox-display-start").read_text(encoding="utf-8")
    assert 'QT_QPA_EVDEV_TOUCHSCREEN_PARAMETERS="rotate=0:invertx=1"' in display_start
    assert "QT_QPA_EGLFS_ROTATION" not in display_start

    hardware_cfg = (REPO_ROOT / "scripts" / "02-hardware-config.sh").read_text(encoding="utf-8")
    assert "dtoverlay=piscreen,speed=18000000,drm,rotate=0,penirq_recheck_delay_usecs=100" in hardware_cfg


def test_unified_state_schema_across_all_writers(isolated_runtime, buttons_module, chatbot_module, monkeypatch):
    state_file = str(isolated_runtime / "state.json")
    required_keys = {"version", "state", "text", "question", "answer", "event", "event_ts", "owner", "ts"}

    monkeypatch.setattr(chatbot_module.AIChatBot, "load_vosk_model", lambda self: None)
    monkeypatch.setattr(chatbot_module.AIChatBot, "_init_filler_player", lambda self: None)
    bot = chatbot_module.AIChatBot()
    bot.update_display("answering", "Working...")
    assert required_keys.issubset(robot_ipc.read_display_state(state_file).keys())

    buttons_module.write_display_state("happy_speaking", text="Fun", answer="Fun")
    assert required_keys.issubset(robot_ipc.read_display_state(state_file).keys())


def test_setup_state_shell_library(tmp_path):
    state_json = tmp_path / "setup-state.json"
    lib_path = REPO_ROOT / "scripts" / "lib" / "setup-state.sh"
    script = f"""
set -euo pipefail
source "{lib_path}"
STATE_DIR="{tmp_path}"
STATE_FILE="{state_json}"
init_state
test "$(count_completed_steps)" = "0"
mark_step_complete "04-ollama-setup.sh"
is_step_complete "04-ollama-setup.sh"
test "$(count_completed_steps)" = "1"
reset_state
test "$(count_completed_steps)" = "0"
"""
    res = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
    assert res.returncode == 0, f"setup-state.sh test failed: {res.stderr}"


def test_no_rfc1918_private_ips_in_tracked_files():
    # Construct RFC1918 pattern dynamically so this test file never self-matches
    oct_192 = "192" + r"\." + "168" + r"\.\d{1,3}\.\d{1,3}"
    oct_10 = r"\b" + "10" + r"\.\d{1,3}\.\d{1,3}\.\d{1,3}\b"
    oct_172 = r"\b" + "172" + r"\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}\b"
    pattern = re.compile(f"({oct_192}|{oct_10}|{oct_172})")

    text_exts = {
        ".py", ".sh", ".md", ".qml", ".ini", ".txt", ".yml", ".yaml",
        ".service", ".conf", ".kt", ".kts", ".json", ".xml", ".svg", "",
    }
    skip_dirs = {".git", "__pycache__", ".pytest_cache", ".ruff_cache", ".gradle", ".kotlin", "build", ".idea"}
    self_path = Path(__file__).resolve()

    hits = []
    for root, dirs, files in os.walk(REPO_ROOT):
        dirs[:] = [d for d in dirs if d not in skip_dirs]
        for fname in files:
            p = Path(root) / fname
            if p.resolve() == self_path:
                continue
            if p.suffix.lower() not in text_exts:
                continue
            try:
                content = p.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for lineno, line in enumerate(content.splitlines(), 1):
                if pattern.search(line):
                    hits.append(f"{p.relative_to(REPO_ROOT)}:{lineno}: {line.strip()}")

    assert hits == [], "Found private RFC1918 IPs:\n" + "\n".join(hits)


def test_no_legacy_tmp_runtime_paths_in_active_files():
    forbidden = (
        "/tmp/ai-chatbot.sock",
        "/tmp/shatrox-motor-control.sock",
        "/tmp/ai-camera",
        "/tmp/ai-recordings",
        "/tmp/ai-qa-display.txt",
        "/tmp/shatrox-state.json",
        "/tmp/shatrox-motion.json",
        "/tmp/shatrox-display.log",
        "/tmp/shatrox-latest-photo.jpg",
        "/tmp/shatrox-photo-trigger",
        "/tmp/shatrox-touch-trigger",
        "/tmp/shatrox-volume-status",
    )
    skip_dirs = {".git", "__pycache__", ".pytest_cache", ".ruff_cache", "tests", "images"}
    self_path = Path(__file__).resolve()
    hits = []
    for root, dirs, files in os.walk(REPO_ROOT):
        dirs[:] = [d for d in dirs if d not in skip_dirs]
        for fname in files:
            p = Path(root) / fname
            if p.resolve() == self_path:
                continue
            if p.suffix.lower() not in {".py", ".sh", ".md", ".qml", ".ini", ".txt", ".yml", ".yaml", ".service", ".conf", ""}:
                continue
            try:
                content = p.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for lineno, line in enumerate(content.splitlines(), 1):
                for bad in forbidden:
                    if bad in line:
                        hits.append(f"{p.relative_to(REPO_ROOT)}:{lineno}: {bad}")
    assert hits == [], "Legacy /tmp runtime paths found:\n" + "\n".join(hits)


def _jpeg_has_exif_gps(data: bytes) -> bool:
    """Pure-Python JPEG APP1 Exif/GPS IFD (tag 0x8825) scanner."""
    if not data.startswith(b"\xff\xd8"):
        return False
    pos = 2
    n = len(data)
    while pos + 4 <= n:
        if data[pos] != 0xFF:
            break
        marker = data[pos + 1]
        pos += 2
        if marker in (0xD9, 0xDA):  # EOI or SOS
            break
        if marker == 0x01 or (0xD0 <= marker <= 0xD7):
            continue
        seg_len = struct.unpack(">H", data[pos : pos + 2])[0]
        seg = data[pos + 2 : pos + seg_len]
        pos += seg_len
        if marker == 0xE1 and seg.startswith(b"Exif\x00\x00"):
            tiff = seg[6:]
            if len(tiff) < 8:
                continue
            endian = "<" if tiff[:2] == b"II" else ">"
            ifd0_off = struct.unpack(endian + "I", tiff[4:8])[0]
            if ifd0_off + 2 > len(tiff):
                continue
            count = struct.unpack(endian + "H", tiff[ifd0_off : ifd0_off + 2])[0]
            for i in range(count):
                entry_off = ifd0_off + 2 + i * 12
                if entry_off + 12 > len(tiff):
                    break
                tag = struct.unpack(endian + "H", tiff[entry_off : entry_off + 2])[0]
                if tag == 0x8825:  # GPSInfo IFD pointer
                    return True
    return False


def test_docs_command_inventory_and_mermaid_fences_have_no_gaps():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    architecture = (REPO_ROOT / "docs" / "VOICE_ARCHITECTURE.md").read_text(encoding="utf-8")
    agents = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")

    # Every Stage 1 command category in code must be documented in the
    # user-facing command reference and the architecture routing table.
    system_tools_src = (REPO_ROOT / "python" / "system_tools.py").read_text(encoding="utf-8")
    detector = system_tools_src[
        system_tools_src.index("def detect_command_category"):system_tools_src.index("def set_volume")
    ]
    categories = sorted(set(re.findall(r"return '([A-Z][A-Z_]+)'", detector)))
    assert len(categories) >= 17
    readme_commands = readme[readme.index("**Complete voice command reference**"):]
    readme_commands = readme_commands[:readme_commands.index("Motion/vision commands are interruptible")]
    arch_routing = architecture[architecture.index("## 11. Command Routing and Precedence"):]
    arch_routing = arch_routing[:arch_routing.index("## 12. Telemetry Flow")]
    for category in categories:
        assert f"`{category}`" in readme_commands, f"README command reference missing {category}"
        assert f"`{category}`" in arch_routing, f"VOICE_ARCHITECTURE routing map missing {category}"

    # Every chatbot socket command in handle_command must be in README and AGENTS.
    chatbot_src = (REPO_ROOT / "python" / "ai-chatbot.py").read_text(encoding="utf-8")
    handler = chatbot_src[chatbot_src.index("def handle_command"):chatbot_src.index("def socket_handler")]
    socket_commands = sorted(
        set(re.findall(r'command == "([A-Z_]+)"', handler))
        | set(re.findall(r'command\.startswith\("([A-Z_]+):', handler))
    )
    assert len(socket_commands) >= 10
    readme_ipc = readme[readme.index("`/run/ai-robot/ai-chatbot.sock` accepts"):]
    readme_ipc = readme_ipc[:readme_ipc.index("Motor socket JSON actions")]
    for command in socket_commands:
        assert (f"`{command}`" in readme_ipc or f"`{command}:" in readme_ipc), f"README IPC table missing {command}"
        assert (f"`{command}`" in agents or f"`{command}:" in agents), f"AGENTS.md IPC contract missing {command}"

    # Every motor socket JSON action in code must be documented in README.
    motor_src = (REPO_ROOT / "python" / "motor_controller.py").read_text(encoding="utf-8")
    motor_actions = sorted(set(re.findall(r'action == "([a-z_]+)"', motor_src)))
    assert len(motor_actions) >= 13
    readme_socket = readme[readme.index("### Socket API"):]
    readme_socket = readme_socket[:readme_socket.index("### Obstacle Avoidance")]
    for action in motor_actions:
        assert f"`{action}`" in readme_socket, f"README motor socket API missing {action}"

    # Mandatory closure instructions must remain present in AGENTS.md.
    assert "## 8. Mandatory Closure After Every Change (Definition of Done)" in agents
    assert "**No-gaps rule:**" in agents

    # All Markdown docs must have balanced code fences (Mermaid/ASCII charts).
    markdown_files = [
        REPO_ROOT / "README.md",
        REPO_ROOT / "AGENTS.md",
        REPO_ROOT / "VERIFICATION_GUIDE.md",
        *sorted((REPO_ROOT / "docs").rglob("*.md")),
    ]
    for path in markdown_files:
        content = path.read_text(encoding="utf-8")
        assert content.count("```") % 2 == 0, f"Unbalanced code fences in {path.relative_to(REPO_ROOT)}"
        for block in re.findall(r"```mermaid\n(.*?)```", content, re.S):
            lines = [line.strip() for line in block.splitlines() if line.strip()]
            if lines and lines[0].startswith("sequenceDiagram"):
                for line in lines[1:]:
                    if line.startswith("%%"):
                        continue
                    assert ";" not in line, (
                        f"Semicolon breaks GitHub Mermaid sequenceDiagram in "
                        f"{path.relative_to(REPO_ROOT)}: {line}"
                    )


def test_docs_are_organized_and_markdown_links_resolve():
    docs = REPO_ROOT / "docs"

    # Current reference docs stay at docs/ top level; plans and results use
    # dedicated subfolders so the tree is easy to scan.
    assert {p.name for p in docs.glob("*.md")} == {
        "README.md",
        "ANDROID_APP.md",
        "BOM.md",
        "HARDWARE_CONNECTIONS.md",
        "VOICE_ARCHITECTURE.md",
    }
    assert {p.name for p in (docs / "plans").glob("*.md")} == {
        "ANDROID_APP_PLAN.md",
        "ARM_UPGRADE_PLAN.md",
        "MOTION_PERCEPTION_ROADMAP.md",
        "POWER_SUPPLY_PLAN.md",
        "PRODUCTION_DFM_PLAN.md",
        "PULSE_SYSTEM_DIAGNOSTICS_PLAN.md",
        "REPEAT_COMMAND_PLAN.md",
        "RUST_MIGRATION_EVALUATION.md",
        "VISION_NAVIGATION_PLAN.md",
        "VOICE_ROADMAP.md",
    }
    assert {p.name for p in (docs / "results").glob("*.md")} == {
        "ANDROID_APP_RESULTS.md",
        "ARABIC_EGYPTIAN_FEASIBILITY_SPIKE.md",
        "PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md",
        "VISION_NAVIGATION_RESULTS.md",
        "VISUAL_CLEARANCE_RESULTS.md",
        "VOICE_PHASE0_BASELINE.md",
        "VOICE_PHASE1_GATE_CLOSURE.md",
        "VOICE_PHASE1_RESULTS.md",
        "VOICE_PHASE2C_RESULTS.md",
        "WEB_SEARCH_RESULTS.md",
    }

    # The documentation index must link every document.
    index = (docs / "README.md").read_text(encoding="utf-8")
    for path in sorted(docs.rglob("*.md")):
        if path == docs / "README.md":
            continue
        assert path.relative_to(docs).as_posix() in index, f"docs/README.md missing {path.name}"

    # Relative Markdown links in root/docs/tools docs must resolve on disk.
    link_re = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
    checked_files = [
        REPO_ROOT / "README.md",
        REPO_ROOT / "AGENTS.md",
        REPO_ROOT / "VERIFICATION_GUIDE.md",
        REPO_ROOT / "tools" / "phase1-gates" / "README.md",
        *sorted(docs.rglob("*.md")),
    ]
    for md_file in checked_files:
        content = md_file.read_text(encoding="utf-8")
        for target in link_re.findall(content):
            target = target.strip()
            if re.match(r"^(?:https?://|mailto:|#)", target):
                continue
            path_part = target.split("#", 1)[0].split("?", 1)[0]
            if not path_part:
                continue
            resolved = (md_file.parent / path_part).resolve()
            assert resolved.exists(), (
                f"Broken link in {md_file.relative_to(REPO_ROOT)}: {target}"
            )


def test_android_campaign_hero_and_source_are_present():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "images/android/shatrox-android-feature-graphic.png" in readme
    assert "images/android/shatrox-android-hero.png" not in readme
    required = [
        "images/android/shatrox-android-feature-graphic.png",
        "images/android/shatrox-android-hero.png",
        "images/android/shatrox-android-monitor-dark.png",
        "design/android-campaign/android-campaign.figcraft",
        "design/android-campaign/android-campaign.script.json",
        "design/android-campaign/build_campaign.py",
    ]
    for rel in required:
        assert (REPO_ROOT / rel).is_file(), f"Missing Android campaign asset: {rel}"
    script = (REPO_ROOT / "design/android-campaign/android-campaign.script.json").read_text(
        encoding="utf-8"
    )
    assert "/home/" not in script and "shatrix" not in script


def test_no_exif_gps_in_repo_images():
    gps_images = []
    for img_path in sorted((REPO_ROOT / "images").rglob("*.jpg")):
        if _jpeg_has_exif_gps(img_path.read_bytes()):
            gps_images.append(str(img_path.relative_to(REPO_ROOT)))
    assert gps_images == [], f"Images still contain EXIF GPS metadata: {gps_images}"


def test_phase_a3_config_install_and_rollback_migration(tmp_path):
    cfg = configparser.ConfigParser()
    cfg.read(REPO_ROOT / "config" / "ai-chatbot.ini")
    assert cfg.getboolean("vision_nav", "fast_tracker_enabled") is True
    assert cfg.get("vision_nav", "model_path") == "/usr/share/yolo-models/yolo11n_320.onnx"
    assert cfg.getfloat("vision_nav", "stop_box_height") == 0.92
    assert cfg.getboolean("world_state", "enabled") is True
    assert cfg.getint("world_state", "max_entries") == 20
    assert cfg.getint("world_state", "ttl_seconds") == 600

    step08 = (REPO_ROOT / "scripts" / "08-install-services.sh").read_text(encoding="utf-8")
    assert "python/fast_vision.py" in step08 and "/usr/local/bin/fast_vision.py" in step08
    assert "python/world_state.py" in step08 and "/usr/local/bin/world_state.py" in step08
    step09 = (REPO_ROOT / "scripts" / "09-download-models.sh").read_text(encoding="utf-8")
    assert "yolo11n_320.onnx" in step09 and "verify_sha256" in step09

    m = re.search(
        r"python3 - \"\$SCRIPT_DIR/config/ai-chatbot\.ini\" /etc/ai-chatbot/config\.ini << 'PYEOF'\n(.*?)\nPYEOF",
        step08,
        re.S,
    )
    assert m
    old = configparser.ConfigParser()
    old.read_dict({s: dict(cfg.items(s)) for s in cfg.sections()})
    old.remove_section("vision_nav")
    old.remove_section("world_state")
    target = tmp_path / "target.ini"
    with target.open("w", encoding="utf-8") as f:
        old.write(f)

    res = subprocess.run(
        ["python3", "-", str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(target)],
        input=m.group(1),
        capture_output=True,
        text=True,
        check=True,
    )
    assert "vision_nav.fast_tracker_enabled" in res.stdout
    assert "world_state.enabled" in res.stdout

    migrated = configparser.ConfigParser()
    migrated.read(target)
    migrated.set("vision_nav", "fast_tracker_enabled", "false")
    migrated.set("world_state", "enabled", "false")
    with target.open("w", encoding="utf-8") as f:
        migrated.write(f)

    subprocess.run(
        ["python3", "-", str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(target)],
        input=m.group(1),
        capture_output=True,
        text=True,
        check=True,
    )
    after = configparser.ConfigParser()
    after.read(target)
    assert after.getboolean("vision_nav", "fast_tracker_enabled") is False
    assert after.getboolean("world_state", "enabled") is False

    # Verify stop_box_height migrates old defaults (0.78 and 0.85) -> 0.92 while preserving custom values
    for old_val, expected_val in (("0.78", "0.92"), ("0.85", "0.92"), ("0.88", "0.88")):
        after.set("vision_nav", "stop_box_height", old_val)
        with target.open("w", encoding="utf-8") as f:
            after.write(f)
        subprocess.run(
            ["python3", "-", str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(target)],
            input=m.group(1),
            capture_output=True,
            text=True,
            check=True,
        )
        check_cfg = configparser.ConfigParser()
        check_cfg.read(target)
        assert check_cfg.get("vision_nav", "stop_box_height") == expected_val


def test_phase_a3b_visual_explore_install_migration_and_model_contract(tmp_path):
    cfg = configparser.ConfigParser()
    cfg.read(REPO_ROOT / "config" / "ai-chatbot.ini")
    assert cfg.getboolean("visual_explore", "enabled") is True
    assert cfg.get("visual_explore", "model_path") == (
        "/usr/share/yolo-models/depth_anything_v2_small_uint8.onnx"
    )
    assert cfg.getint("visual_explore", "input_width") == 168
    assert cfg.getint("visual_explore", "input_height") == 126
    assert cfg.getint("visual_explore", "num_threads") == 3
    assert cfg.getfloat("visual_explore", "hint_ttl_s") == 0.6
    assert cfg.getfloat("visual_explore", "stall_mad_threshold") == 3.2
    assert cfg.getfloat("visual_explore", "stall_seconds") == 2.5

    step08 = (REPO_ROOT / "scripts" / "08-install-services.sh").read_text(encoding="utf-8")
    assert "python/depth_clearance.py" in step08
    assert "/usr/local/bin/depth_clearance.py" in step08
    step09 = (REPO_ROOT / "scripts" / "09-download-models.sh").read_text(encoding="utf-8")
    assert "depth_anything_v2_small_uint8.onnx" in step09
    assert "fcf51f1b230362b28690bb9d1809bf0431f29cad20534e3f589bd7285547f20d" in step09
    model_urls = (REPO_ROOT / "models" / "model-urls.txt").read_text(encoding="utf-8")
    assert "depth_anything_v2_small_uint8.onnx" in model_urls
    assert "onnx-community/depth-anything-v2-small" in model_urls

    m = re.search(
        r"python3 - \"\$SCRIPT_DIR/config/ai-chatbot\.ini\" /etc/ai-chatbot/config\.ini << 'PYEOF'\n(.*?)\nPYEOF",
        step08,
        re.S,
    )
    assert m
    old = configparser.ConfigParser()
    old.read_dict({s: dict(cfg.items(s)) for s in cfg.sections()})
    old.remove_section("visual_explore")
    target = tmp_path / "target.ini"
    with target.open("w", encoding="utf-8") as f:
        old.write(f)

    subprocess.run(
        ["python3", "-", str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(target)],
        input=m.group(1),
        capture_output=True,
        text=True,
        check=True,
    )
    migrated = configparser.ConfigParser()
    migrated.read(target)
    assert migrated.getboolean("visual_explore", "enabled") is True
    migrated.set("visual_explore", "enabled", "false")
    with target.open("w", encoding="utf-8") as f:
        migrated.write(f)

    subprocess.run(
        ["python3", "-", str(REPO_ROOT / "config" / "ai-chatbot.ini"), str(target)],
        input=m.group(1),
        capture_output=True,
        text=True,
        check=True,
    )
    after = configparser.ConfigParser()
    after.read(target)
    assert after.getboolean("visual_explore", "enabled") is False
