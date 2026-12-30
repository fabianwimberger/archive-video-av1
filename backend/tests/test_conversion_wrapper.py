"""Tests for conversion wrapper configuration."""

import re
import subprocess
import pytest
from pathlib import Path

from app.services.lifecycle import ANIMATED_SVT_PARAMS, BASE_SVT_PARAMS, BUILTIN_PRESETS


WRAPPER = Path(__file__).resolve().parents[2] / "scripts" / "conversion_wrapper.sh"
BUILD_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "build.sh"


@pytest.mark.parametrize("script_path", [WRAPPER, BUILD_SCRIPT])
def test_language_preference_order(script_path):
    script = script_path.read_text()
    start = script.index("find_preferred_stream() {")
    end = script.index("\n}\n", start) + 3
    command = (
        script[start:end] + '\nfind_preferred_stream "1,eng\n2,ger\n3,ger" "ger,eng"\n'
    )
    result = subprocess.run(
        ["bash", "-c", command], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "2"


def test_track_selection_defaults_are_configurable():
    script = WRAPPER.read_text()

    assert 'AUDIO_TRACK_MODE="${AUDIO_TRACK_MODE:-preferred}"' in script
    assert 'SUBTITLE_TRACK_MODE="${SUBTITLE_TRACK_MODE:-preferred}"' in script
    assert (
        'PREFERRED_AUDIO_LANGUAGES="${PREFERRED_AUDIO_LANGUAGES:-ger,deu,de,eng,en}"'
        in script
    )
    assert (
        'PREFERRED_SUBTITLE_LANGUAGES="${PREFERRED_SUBTITLE_LANGUAGES:-ger,deu,de,eng,en}"'
        in script
    )


def test_all_track_modes_are_supported():
    script = WRAPPER.read_text()

    assert 'AUDIO_TRACK_MODE" in' in script
    assert 'audio_map="-map 0:a"' in script
    assert 'SUBTITLE_TRACK_MODE" in' in script
    assert 'sub_map="-map 0:s?"' in script
    assert "none)" in script


def _run_subtitle_codec_flags(probe: str, mode: str, preferred_ord: str = "") -> str:
    script = WRAPPER.read_text()
    functions = "\n".join(
        _function_body(script, name)
        for name in (
            "probe_get",
            "probe_field",
            "probe_ordinals",
            "subtitle_codec_flags",
        )
    )
    command = (
        f"PROBE=$(cat <<'PROBE_EOF'\n{probe}\nPROBE_EOF\n)\n"
        f"{functions}\n"
        'subtitle_codec_flags "$1" "$2"'
    )
    result = subprocess.run(
        ["bash", "-c", command, "-", mode, preferred_ord],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def _subtitle_probe(*codecs: str) -> str:
    lines = ['streams.stream.0.codec_type="video"', "streams.stream.0.index=0"]
    for index, codec in enumerate(codecs, start=1):
        lines += [
            f'streams.stream.{index}.codec_type="subtitle"',
            f"streams.stream.{index}.index={index}",
            f'streams.stream.{index}.codec_name="{codec}"',
        ]
    return "\n".join(lines)


@pytest.mark.parametrize(
    "codecs,expected",
    [
        (("mov_text", "subrip", "mov_text"), "-c:s copy -c:s:0 srt -c:s:2 srt"),
        (("mov_text", "mov_text"), "-c:s copy -c:s:0 srt -c:s:1 srt"),
        (("subrip", "ass"), "-c:s copy"),
        ((), "-c:s copy"),
    ],
)
def test_all_mode_converts_only_mov_text_subtitles(codecs, expected):
    flags = _run_subtitle_codec_flags(_subtitle_probe(*codecs), "all")
    assert flags == expected


@pytest.mark.parametrize(
    "codec,expected",
    [("mov_text", "-c:s srt"), ("subrip", "-c:s copy")],
)
def test_preferred_mode_converts_a_mov_text_subtitle(codec, expected):
    probe = _subtitle_probe("subrip", codec)
    assert _run_subtitle_codec_flags(probe, "preferred", "2") == expected


def test_attachments_travel_with_the_video_branch():
    """Fonts and cover files must not be lost when the branches are muxed."""
    script = WRAPPER.read_text()
    start = script.index("nice -n 10 ffmpeg -v quiet -progress")
    branch = script[start : script.index("2>&1 &", start)]
    recorded = script[
        script.index('FFMPEG_CMD_V="') : script.index('echo "CMD:$FFMPEG_CMD_V"')
    ]

    for command in (branch, recorded):
        assert "-map 0:t?" in command
        assert "-c:t copy" in command


def _run_probe_helpers(probe: str, functions: tuple[str, ...], snippet: str) -> str:
    script = WRAPPER.read_text()
    sources = "\n".join(_function_body(script, name) for name in functions)
    command = (
        f"PROBE=$(cat <<'PROBE_EOF'\n{probe}\nPROBE_EOF\n)\n{sources}\n{snippet}\n"
    )
    result = subprocess.run(
        ["bash", "-c", command], capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


def test_cover_stream_before_the_main_video_keeps_the_video():
    probe = "\n".join(
        [
            'streams.stream.0.codec_type="video"',
            "streams.stream.0.index=0",
            "streams.stream.0.disposition.attached_pic=1",
            'streams.stream.0.codec_name="mjpeg"',
            'streams.stream.1.codec_type="video"',
            "streams.stream.1.index=1",
            "streams.stream.1.disposition.attached_pic=0",
            'streams.stream.1.codec_name="h264"',
        ]
    )
    output = _run_probe_helpers(
        probe,
        (
            "probe_get",
            "probe_field",
            "probe_ordinals",
            "select_main_video_ord",
            "select_cover_ords",
        ),
        'echo "$(select_main_video_ord)"; select_cover_ords',
    )
    lines = output.splitlines()

    assert lines[0] == "1", "the cover must not become the main video"
    assert lines[1:] == ["0"]


def test_cover_stream_without_dimensions_is_skipped():
    probe = "\n".join(
        [
            'streams.stream.0.codec_type="video"',
            "streams.stream.0.index=0",
            "streams.stream.0.disposition.attached_pic=1",
            'streams.stream.0.codec_name="mjpeg"',
            "streams.stream.0.width=0",
            "streams.stream.0.height=0",
            'streams.stream.1.codec_type="video"',
            "streams.stream.1.index=1",
            "streams.stream.1.disposition.attached_pic=0",
            'streams.stream.1.codec_name="h264"',
            "streams.stream.1.width=1920",
            "streams.stream.1.height=1080",
            'streams.stream.2.codec_type="video"',
            "streams.stream.2.index=2",
            "streams.stream.2.disposition.attached_pic=1",
            'streams.stream.2.codec_name="png"',
            "streams.stream.2.width=600",
            "streams.stream.2.height=600",
        ]
    )
    output = _run_probe_helpers(
        probe,
        ("probe_get", "probe_field", "cover_has_dimensions"),
        "if cover_has_dimensions 0; then echo copied; else echo skipped; fi; "
        "if cover_has_dimensions 2; then echo copied; else echo skipped; fi",
    )
    assert output.splitlines() == ["skipped", "copied"]

    script = WRAPPER.read_text()
    assert 'if ! cover_has_dimensions "$probe_ord"; then' in script
    assert script.index('if ! cover_has_dimensions "$probe_ord"; then') < script.index(
        'cover_map="${cover_map} -map 0:${probe_ord}"'
    )


def test_video_branch_maps_the_selected_video_stream():
    script = WRAPPER.read_text()

    assert script.count("-map 0:$video_map") == 2


def test_cover_art_is_kept_as_an_attachment():
    script = WRAPPER.read_text()

    assert "stream_disposition=attached_pic" in script
    assert "disposition.attached_pic" in script
    assert "--attachment-mime-type" in script
    assert '"${cover_attach_args[@]}"' in script
    # The main video filter chain must not touch a copied cover stream.
    assert 'vf="-filter:v:0 $vf_parts"' in script
    # Extraction failures fall back to a copied video stream instead of a loss.
    assert 'cover_map="${cover_map} -map 0:${probe_ord}"' in script
    assert '"${cover_files[@]}"' in script


def test_output_carries_the_job_identity():
    """A competing node recognises its own output by this tag."""
    script = WRAPPER.read_text()

    assert 'CONVERSION_JOB_ID="${CONVERSION_JOB_ID:-}"' in script
    assert "<Name>CONVERSION_JOB_ID</Name>" in script
    assert '"$JOB_ID_XML"' in script


def test_mixed_subtitle_codecs_are_no_longer_only_a_warning():
    assert "some subtitle tracks may fail to remux" not in WRAPPER.read_text()


@pytest.mark.parametrize(
    "source,output,expected",
    [
        ("", "10", "unknown"),
        ("N/A", "10", "unknown"),
        ("0", "10", "unknown"),
        ("", "", "mismatch"),
        ("", "N/A", "mismatch"),
        ("N/A", "0", "mismatch"),
        ("10", "", "mismatch"),
        ("10", "N/A", "mismatch"),
        ("10", "9.5", "ok"),
        ("10", "11.5", "ok"),
        ("10", "12.5", "mismatch"),
    ],
)
def test_duration_check_only_fails_on_a_real_mismatch(source, output, expected):
    fn = _function_body(WRAPPER.read_text(), "duration_check")
    result = subprocess.run(
        ["bash", "-c", fn + '\nduration_check "$1" "$2"', "-", source, output],
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == expected


def test_unknown_source_duration_keeps_the_muxed_file():
    script = WRAPPER.read_text()

    assert 'if [[ "$duration_state" == "unknown" ]]; then' in script
    assert "keeping the muxed file" in script
    # The failure path must stay for a genuine mismatch.
    assert 'elif [[ "$duration_state" != "ok" ]]; then' in script


def test_video_only_sources_are_supported():
    """Silent films must convert; only the audio branch is optional."""
    script = WRAPPER.read_text()

    assert "ERROR:No audio streams found" not in script
    assert "No audio streams found; converting video only" in script
    assert (
        "if [[ $has_audio -eq 1 ]]; then\n    { measure_and_encode_audio; }" in script
    )
    # The muxer takes the audio branch only when it exists.
    assert 'mux_inputs=("$tmp_video")' in script
    assert '[[ $has_audio -eq 1 ]] && mux_inputs+=("$tmp_audio")' in script


def test_pgo_training_uses_preferred_audio_stream():
    script = BUILD_SCRIPT.read_text()

    assert (
        'PREFERRED_AUDIO_LANGUAGES="${PREFERRED_AUDIO_LANGUAGES:-ger,deu,de,eng,en}"'
        in script
    )
    assert (
        'preferred_audio=$(find_preferred_stream "$audio_streams" "$PREFERRED_AUDIO_LANGUAGES")'
        in script
    )
    assert 'ffmpeg -hide_banner -i "$f" -map 0:$audio_idx -t 10' in script
    # Mirrors the runtime video/audio split; both seek past black/logo intros.
    assert (
        'ffmpeg -hide_banner -ss "$train_ss" -i "$f" -map 0:v:0 -an -sn -dn -t 15'
        in script
    )
    assert (
        'ffmpeg -hide_banner -ss "$train_ss" -i "$f" -map 0:$audio_idx -vn -sn -dn -t 15'
        in script
    )


def test_pgo_training_checks_the_crop_detection_status():
    """A failing instrumented ffmpeg must not look like a crop miss."""
    script = BUILD_SCRIPT.read_text()

    assert 'if ! crop_log=$(ffmpeg -hide_banner -ss "$train_ss"' in script
    assert "Crop detection could not run" in script
    assert 'crop=$(echo "$crop_log"' in script


def test_only_video_branch_emits_progress():
    script = WRAPPER.read_text()

    assert "-progress -" in script

    start = script.index("measure_and_encode_audio()")
    end = script.index("\n}\n", start)
    audio_branch = script[start:end]

    assert "-progress" not in audio_branch


def test_pgo_training_svt_base_matches_builtin_presets():
    """PGO training's base SVT params must match BUILTIN_PRESETS, or the
    profiled encoder settings silently diverge from what real jobs use."""
    script = BUILD_SCRIPT.read_text()

    match = re.search(r'base_svt="([^"]+)"', script)
    assert match, 'base_svt="..." literal not found in build.sh'
    assert match.group(1) == BASE_SVT_PARAMS

    match = re.search(r'animated_svt="([^"]+)"', script)
    assert match, 'animated_svt="..." literal not found in build.sh'
    assert match.group(1) == ANIMATED_SVT_PARAMS


def test_pgo_training_numbers_match_builtin_presets():
    """Per-prefix CRF/film-grain in build.sh must match BUILTIN_PRESETS."""
    script = BUILD_SCRIPT.read_text()
    presets = {p["name"]: p for p in BUILTIN_PRESETS}

    default_crf = re.search(r"\n\s*preset_crf=(\d+)\n\s*svt_base=", script)
    assert default_crf, "default preset_crf=... literal not found in build.sh"
    assert int(default_crf.group(1)) == presets["Default"]["crf"]

    animated_block = re.search(r"animated_\*\)(.*?);;", script, re.DOTALL)
    assert animated_block, "animated_*) case block not found in build.sh"
    animated_crf = re.search(r"preset_crf=(\d+)", animated_block.group(1))
    assert animated_crf and int(animated_crf.group(1)) == presets["Animated"]["crf"]

    grainy_block = re.search(r"grainy_\*\)(.*?);;", script, re.DOTALL)
    assert grainy_block, "grainy_*) case block not found in build.sh"
    grainy_crf = re.search(r"preset_crf=(\d+)", grainy_block.group(1))
    assert grainy_crf and int(grainy_crf.group(1)) == presets["Grainy"]["crf"]
    grainy_grain = re.search(r"film-grain=(\d+)", grainy_block.group(1))
    assert grainy_grain, "film-grain=... not found in grainy_*) block"
    assert f"film-grain={grainy_grain.group(1)}" in presets["Grainy"]["svt_params"]

    verygrainy_block = re.search(r"verygrainy_\*\)(.*?);;", script, re.DOTALL)
    assert verygrainy_block, "verygrainy_*) case block not found in build.sh"
    verygrainy_crf = re.search(r"preset_crf=(\d+)", verygrainy_block.group(1))
    assert (
        verygrainy_crf and int(verygrainy_crf.group(1)) == presets["Very Grainy"]["crf"]
    )
    verygrainy_grain = re.search(r"film-grain=(\d+)", verygrainy_block.group(1))
    assert verygrainy_grain, "film-grain=... not found in verygrainy_*) block"
    assert (
        f"film-grain={verygrainy_grain.group(1)}"
        in presets["Very Grainy"]["svt_params"]
    )


def test_pgo_training_matches_runtime_encode_constants():
    """-preset/keyint/luminance-qp-bias in build.sh must match conversion_wrapper.sh."""
    build_script = BUILD_SCRIPT.read_text()
    wrapper_script = WRAPPER.read_text()

    assert all(p["encoder_preset"] == 4 for p in BUILTIN_PRESETS)
    assert "-preset 4 -crf $preset_crf -svtav1-params" in build_script
    assert "-preset $PRESET -crf $CRF $svt_params_arg" in wrapper_script
    assert ":keyint=10s" in build_script
    assert "keyint=10s" in wrapper_script

    assert "luminance-qp-bias=10" in build_script
    assert 'luma_svt="luminance-qp-bias=10"' in wrapper_script


def _extract_crop_detect_block():
    script = WRAPPER.read_text()
    start = script.index("        orig_width=$(probe_field")
    end = script.index('echo "STATUS:Consensus:')
    return script[start:end]


def test_crop_detect_filters_asymmetric_samples_before_consensus():
    """Dark scenes yield one-sided crops; real letterboxes are symmetric."""
    block = _extract_crop_detect_block()

    assert "dx = x - (ow - w - x)" in block
    assert "dy = y - (oh - h - y)" in block
    assert "(dx <= 8 && dy <= 8)" in block
    assert '$symmetric" == "yes"' in block
    assert "rejected, asymmetric - likely a dark scene" in block

    # orig_width/orig_height must be resolved once, before sampling starts,
    # so every sample can be checked for symmetry as it comes in.
    assert block.index("orig_width=$(probe_field") < block.index("for percent in")


def test_crop_detect_consensus_threshold_lowered_after_symmetry_filter():
    """Two matching symmetric samples suffice once outliers are filtered."""
    block = _extract_crop_detect_block()

    assert "if ($1 >= 2) print $2" in block
    assert "if ($1 >= 3) print $2" not in block

    # The threshold relies on the symmetry filter to have already run.
    assert block.index('$symmetric" == "yes"') < block.index("if ($1 >= 2)")


def test_crop_detect_symmetry_check_runs_synthetic_samples_correctly():
    """Real samples where 6 of 8 cropdetect windows were dark-scene misses."""
    script = WRAPPER.read_text()
    match = re.search(
        r"symmetric=\$\(echo \"\$crop_value\" \| awk -F'\[=:\]' -v ow=\"\$orig_width\" -v oh=\"\$orig_height\" '(\{.*?\})'\)",
        script,
        re.DOTALL,
    )
    assert match, "symmetry-check awk block not found in conversion_wrapper.sh"
    awk_program = match.group(1)

    samples = {
        "crop=1920:816:0:132": "yes",
        "crop=1764:812:124:136": "no",
        "crop=1912:816:8:132": "yes",
        "crop=1784:816:136:132": "no",
        "crop=992:708:872:238": "no",
        "crop=1812:708:46:136": "no",
        "crop=1880:816:0:132": "no",
    }
    for crop_value, expected in samples.items():
        result = subprocess.run(
            ["awk", "-F", "[=:]", "-v", "ow=1920", "-v", "oh=1080", awk_program],
            input=crop_value,
            capture_output=True,
            text=True,
            check=True,
        )
        assert result.stdout.strip() == expected, crop_value


def _run_match_source_permissions(tmp_path, source_mode, env=None, path=None):
    script = WRAPPER.read_text()
    start = script.index("match_source_permissions() {")
    end = script.index("\n}\n", start) + 3
    source = tmp_path / "source.mkv"
    target = tmp_path / ".source_conv.mkv.XXXX.tmp"
    source.write_bytes(b"source")
    target.write_bytes(b"output")
    source.chmod(source_mode)
    target.chmod(0o600)
    result = subprocess.run(
        [
            "bash",
            "-c",
            script[start:end] + 'match_source_permissions "$1"',
            "-",
            target,
        ],
        capture_output=True,
        text=True,
        env={
            "PATH": f"{path}:/usr/bin:/bin" if path else "/usr/bin:/bin",
            "INPUT_FILE": str(source),
            "OUTPUT_FILE_MODE": "0644",
            **(env or {}),
        },
    )
    return result, source, target


@pytest.mark.parametrize("mode", [0o644, 0o664, 0o640])
def test_output_mirrors_source_mode_and_owner(tmp_path, mode):
    result, source, target = _run_match_source_permissions(tmp_path, mode)
    assert result.returncode == 0, result.stdout
    assert target.stat().st_mode & 0o7777 == mode
    assert (target.stat().st_uid, target.stat().st_gid) == (
        source.stat().st_uid,
        source.stat().st_gid,
    )
    assert "STATUS:" not in result.stdout


def _stub(bin_dir, name, body):
    bin_dir.mkdir(exist_ok=True)
    stub = bin_dir / name
    stub.write_text(f"#!/bin/bash\n{body}\n")
    stub.chmod(0o755)


def test_output_owner_falls_back_to_puid_pgid(tmp_path):
    # A squashing mount refuses chown to the source owner but may still allow
    # the configured one.
    bin_dir = tmp_path / "bin"
    calls = tmp_path / "calls"
    _stub(
        bin_dir,
        "chown",
        f'echo "$*" >> "{calls}"\n[[ "$1" == --reference=* ]] && exit 1\nexit 0',
    )
    result, _source, _target = _run_match_source_permissions(
        tmp_path, 0o644, env={"PUID": "1000", "PGID": "1001"}, path=bin_dir
    )
    assert result.returncode == 0
    assert calls.read_text().splitlines()[-1].startswith("1000:1001 -- ")
    assert "STATUS:" not in result.stdout


def test_output_permission_failures_do_not_fail_the_job(tmp_path):
    # SMB mounts with fixed uid=/gid=/file_mode= refuse both calls.
    bin_dir = tmp_path / "bin"
    _stub(bin_dir, "chown", "exit 1")
    _stub(bin_dir, "chmod", "exit 1")
    result, _source, target = _run_match_source_permissions(
        tmp_path, 0o644, env={"PUID": "1000", "PGID": "1000"}, path=bin_dir
    )
    assert result.returncode == 0
    assert target.stat().st_mode & 0o777 == 0o600
    assert "Could not set output file mode" in result.stdout
    assert "Could not set output file owner" in result.stdout


def test_output_mode_falls_back_to_configured_mode(tmp_path):
    bin_dir = tmp_path / "bin"
    _stub(
        bin_dir,
        "chmod",
        '[[ "$1" == --reference=* ]] && exit 1\nexec /usr/bin/chmod "$@"',
    )
    result, _source, target = _run_match_source_permissions(
        tmp_path, 0o640, env={"OUTPUT_FILE_MODE": "0664"}, path=bin_dir
    )
    assert result.returncode == 0
    assert target.stat().st_mode & 0o777 == 0o664


@pytest.mark.parametrize(
    "value,finite",
    [
        ("-23.5", True),
        ("-70.0", True),
        ("0", True),
        ("12", True),
        ("inf", False),
        ("-inf", False),
        ("nan", False),
        ("", False),
        ("-inf dB", False),
    ],
)
def test_loudnorm_measurements_must_be_finite(value, finite):
    script = WRAPPER.read_text()
    fn = _function_body(script, "is_finite_number")
    result = subprocess.run(
        ["bash", "-c", fn + '\nis_finite_number "$1"', "-", value],
        capture_output=True,
        text=True,
    )
    assert (result.returncode == 0) is finite


def _loudnorm_json(input_i: str) -> str:
    return (
        "{\n"
        f'  "input_i" : "{input_i}",\n'
        '  "input_tp" : "-2.50",\n'
        '  "input_lra" : "7.00",\n'
        '  "input_thresh" : "-33.50",\n'
        '  "output_thresh" : "-33.50",\n'
        '  "normalization_type" : "linear",\n'
        '  "target_offset" : "0.10"\n'
        "}\n"
    )


def _run_audio_branch(tmp_path, measurements: dict[str, str]):
    """Run measure_and_encode_audio with a stubbed ffmpeg.

    measurements maps the source stream index to its loudnorm JSON; a stream
    without an entry produces no measurement output at all.
    """
    bin_dir = tmp_path / "bin"
    json_dir = tmp_path / "json"
    calls = tmp_path / "calls"
    json_dir.mkdir()
    for idx, payload in measurements.items():
        (json_dir / f"{idx}.json").write_text(payload)
    _stub(
        bin_dir,
        "ffmpeg",
        'echo "$*" >> "$CALLS"\n'
        'idx=""\n'
        'prev=""\n'
        'for a in "$@"; do\n'
        '    [ "$prev" = "-map" ] && idx="${a#0:}"\n'
        '    prev="$a"\n'
        "done\n"
        'if [[ "$*" == *print_format=json* ]]; then\n'
        '    [ -f "$JSON_DIR/$idx.json" ] && cat "$JSON_DIR/$idx.json" >&2\n'
        "    exit 0\n"
        "fi\n"
        'for a in "$@"; do out="$a"; done\n'
        'printf audio > "$out"\n'
        "exit 0",
    )

    function_sources = "\n".join(
        _function_body(WRAPPER.read_text(), name)
        for name in ("is_finite_number", "measure_and_encode_audio")
    )
    command = (
        "exec 3>&1\n"
        f'INPUT_FILE="{tmp_path}/source.mkv"\n'
        'TARGET_I="-20"\nTARGET_TP="-2"\nTARGET_LRA="13"\n'
        'AUDIO_BITRATE="64k"\n'
        'audio_map="-map 0:a"\n'
        "audio_indices=(1 2 3)\n"
        f'tmp_audio="{tmp_path}/audio.tmp"\n'
        f'AUDIO_CMD_FILE="{tmp_path}/audio.cmd"\n'
        f'LOUDNORM_JSON="{tmp_path}/loudnorm.json"\n'
        f"{function_sources}\n"
        "measure_and_encode_audio\n"
    )
    result = subprocess.run(
        ["bash", "-c", command],
        capture_output=True,
        text=True,
        env={
            "PATH": f"{bin_dir}:/usr/bin:/bin",
            "CALLS": str(calls),
            "JSON_DIR": str(json_dir),
        },
    )
    return result, calls.read_text().splitlines()


def _stream_filter(command_line: str, stream: int) -> str:
    tokens = command_line.split()
    return tokens[tokens.index(f"-filter:a:{stream}") + 1]


def test_non_finite_measurement_still_downmixes_and_keeps_indices(tmp_path):
    measurements = {
        "1": _loudnorm_json("-23.50"),
        "2": _loudnorm_json("-inf"),
        "3": _loudnorm_json("-31.00"),
    }
    result, call_lines = _run_audio_branch(tmp_path, measurements)
    encode_line = next(line for line in call_lines if "-f matroska" in line)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Audio stream 2 loudnorm measurement is not finite" in result.stdout
    assert "normalization on 2 of 3 track(s)" in result.stdout

    # The silent track keeps its stereo downmix but never sees measured values.
    assert _stream_filter(encode_line, 1) == "aformat=channel_layouts=stereo"
    # Later tracks keep their own (shifted) output positions.
    assert "measured_I=-23.50" in _stream_filter(encode_line, 0)
    assert "measured_I=-31.00" in _stream_filter(encode_line, 2)


def test_missing_measurement_still_fails_the_job(tmp_path):
    result, _ = _run_audio_branch(tmp_path, {"1": _loudnorm_json("-23.50")})

    assert result.returncode == 1
    assert "Failed to parse loudnorm measurements for stream 2" in result.stdout


def test_wrapper_applies_source_permissions_before_publishing():
    script = WRAPPER.read_text()
    assert script.index('match_source_permissions "$pending_output"') < script.index(
        'ln -- "$pending_output" "$OUTPUT_FILE"'
    )


def _function_body(script: str, name: str) -> str:
    start = script.index(f"{name}() {{")
    end = script.index("\n}\n", start) + 3
    return script[start:end]


def _run_with_probe(script: str, probe: str, snippet: str) -> str:
    """Run wrapper helpers against a captured ffprobe -of flat dump."""
    functions = "\n".join(
        _function_body(script, name)
        for name in (
            "probe_get",
            "probe_field",
            "get_total_frames",
            "stream_duration",
            "mapped_source_duration",
        )
    )
    command = (
        f"PROBE=$(cat <<'PROBE_EOF'\n{probe}\nPROBE_EOF\n)\n{functions}\n{snippet}\n"
    )
    result = subprocess.run(
        ["bash", "-c", command], capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


def test_finalize_duration_uses_mapped_streams_not_container():
    """Dropped tracks and container-wide subtitle durations must not fail the job."""
    script = WRAPPER.read_text()
    probe = "\n".join(
        [
            'streams.stream.0.codec_type="video"',
            "streams.stream.0.index=0",
            'streams.stream.0.duration="N/A"',
            'streams.stream.0.tags.DURATION="02:00:33.226000000"',
            'streams.stream.1.codec_type="audio"',
            "streams.stream.1.index=1",
            'streams.stream.1.tags.DURATION="02:00:33.227000000"',
            'streams.stream.2.codec_type="audio"',
            "streams.stream.2.index=2",
            'streams.stream.2.tags.DURATION="02:01:11.264000000"',
            'streams.stream.3.codec_type="subtitle"',
            "streams.stream.3.index=3",
            'streams.stream.3.duration="7271.264000"',
            'streams.stream.3.tags.DURATION="01:59:57.733000000"',
            'format.duration="7271.264000"',
        ]
    )
    duration = _run_with_probe(
        script, probe, "mapped_ords=(0 1 3)\nmapped_source_duration"
    )
    assert abs(float(duration) - 7233.227) < 0.01


def test_finalize_duration_falls_back_to_container_duration():
    script = WRAPPER.read_text()
    probe = "\n".join(
        [
            'streams.stream.0.codec_type="video"',
            "streams.stream.0.index=0",
            'format.duration="1234.500000"',
        ]
    )
    duration = _run_with_probe(script, probe, "mapped_ords=(0)\nmapped_source_duration")
    assert abs(float(duration) - 1234.5) < 0.01
