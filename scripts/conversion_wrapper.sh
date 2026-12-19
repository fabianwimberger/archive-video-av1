#!/bin/bash
# Single-file conversion wrapper for web service
# Outputs structured progress to stdout for Python parser

INPUT_FILE="$1"
OUTPUT_FILE="$2"
CRF="$3"
PRESET="$4"
SVT_PARAMS="$5"
AUDIO_BITRATE="$6"
SKIP_CROP="$7"
MAX_HEIGHT="${8:-1080}"

TEMP_DIR="${TEMP_DIR:-/app/temp}"
AUDIO_TRACK_MODE="${AUDIO_TRACK_MODE:-preferred}"
SUBTITLE_TRACK_MODE="${SUBTITLE_TRACK_MODE:-preferred}"
PREFERRED_AUDIO_LANGUAGES="${PREFERRED_AUDIO_LANGUAGES:-ger,deu,de,eng,en}"
PREFERRED_SUBTITLE_LANGUAGES="${PREFERRED_SUBTITLE_LANGUAGES:-ger,deu,de,eng,en}"
OUTPUT_FILE_MODE="${OUTPUT_FILE_MODE:-0644}"
PUID="${PUID:-}"
PGID="${PGID:-}"
CONVERSION_JOB_ID="${CONVERSION_JOB_ID:-}"

# Cover images extracted for the final mux; cleaned up with the work directory.
cover_files=()

# --- TRAP SIGNALS ---

# pkill -P $$ would miss branch A's ffmpeg (a backgrounded subshell's child,
# not a direct child), so kill the whole process group instead.
kill_all() {
    pkill -g $$ 2>/dev/null
}

cleanup() {
    # kill_all's pkill -g $$ also signals this script's own PID; without
    # disarming the trap first, that self-signal re-enters this handler.
    trap '' SIGTERM SIGINT
    echo "STATUS:Stopping conversion..."
    kill_all

    for f in "$tmp_video" "$tmp_audio" "$audio_log" "$AUDIO_CMD_FILE" "$LOUDNORM_JSON" "$TAGS_XML" "${cover_files[@]}"; do
        [[ -n "$f" && -f "$f" ]] && rm -f "$f"
    done

    exit 1
}
trap cleanup SIGTERM SIGINT

cleanup_files() {
    for f in "$tmp_video" "$tmp_audio" "$audio_log" "$AUDIO_CMD_FILE" "$LOUDNORM_JSON" "$TAGS_XML" "$pending_output" "${cover_files[@]}"; do
        [[ -n "$f" ]] && rm -f -- "$f"
    done
    [[ -n "$work_dir" ]] && rmdir -- "$work_dir" 2>/dev/null
    return 0
}
trap cleanup_files EXIT

echo "STAGE:initializing"

# --- HELPER FUNCTIONS ---

# Helpers read from $PROBE (one ffprobe -of flat dump) instead of re-probing
# the container per field.

# probe_get <escaped-key>: value for a flat "key=value" line (quotes stripped).
# Keys are matched as sed BRE patterns, so callers must escape literal dots.
probe_get() {
    local val
    val=$(sed -n "s/^$1=//p" <<< "$PROBE" | head -1)
    val="${val%\"}"
    val="${val#\"}"
    echo "$val"
}

# probe_ordinals <codec_type>: stream ordinals (== absolute stream index for
# well-formed containers) matching a codec_type, one per line.
probe_ordinals() {
    sed -n "s/^streams\.stream\.\([0-9]\{1,\}\)\.codec_type=\"$1\"\$/\1/p" <<< "$PROBE"
}

# probe_field <ordinal> <field>: a single stream field.
probe_field() {
    probe_get "streams\.stream\.$1\.$2"
}

# probe_stream_list <codec_type>: "index,language" per line, using the stream's
# own index since $ord only matches it without -select_streams.
probe_stream_list() {
    local ord idx lang
    for ord in $(probe_ordinals "$1"); do
        idx=$(probe_field "$ord" index)
        lang=$(probe_get "streams\.stream\.${ord}\.tags\.language")
        echo "${idx},${lang}"
    done
}

get_total_frames() {
    local ord="$1"
    local frames duration fps

    frames=$(probe_field "$ord" nb_frames)

    if [[ ! "$frames" =~ ^[0-9]+$ ]]; then
        duration=$(probe_get 'format\.duration')
        fps=$(probe_field "$ord" r_frame_rate)

        if [[ -n "$duration" && -n "$fps" && "$duration" != "N/A" ]]; then
            frames=$(awk -v d="$duration" -v f="$fps" 'BEGIN { split(f,a,"/"); rate=(a[2]>0)?a[1]/a[2]:0; printf "%.0f", d*rate }')
        fi
    fi
    echo "${frames:-0}"
}

find_preferred_stream() {
    local streams="$1"
    local languages="$2"

    awk -F',' -v languages="$languages" '
        BEGIN {
            count = split(languages, preferred, ",")
            for (i = 1; i <= count; i++) {
                gsub(/^[ \t]+|[ \t]+$/, "", preferred[i])
                preferred[i] = tolower(preferred[i])
            }
        }
        {
            stream_language = tolower($2)
            for (i = 1; i <= count; i++) {
                if (stream_language == preferred[i]) {
                    if (!best_rank || i < best_rank) {
                        best_rank = i
                        best_stream = $1
                    }
                }
            }
        }
        END { if (best_rank) print best_stream }
    ' <<< "$streams"
}

first_stream() {
    awk -F',' 'NF && $1 != "" { print $1; exit }' <<< "$1"
}

# probe_ordinal_for_index <codec_type> <index>: ordinal for a stream index
# returned by find_preferred_stream/first_stream, for feeding into probe_field.
probe_ordinal_for_index() {
    local ord
    for ord in $(probe_ordinals "$1"); do
        [[ "$(probe_field "$ord" index)" == "$2" ]] && { echo "$ord"; return; }
    done
}

# stream_duration <ordinal>: stream duration in seconds from its MKV DURATION
# tag, else its container header field, else frames / frame rate. The tag comes
# first: Matroska often reports the whole container duration as a subtitle
# stream's duration. Empty when the stream reports none of these.
stream_duration() {
    local ord="$1" value

    value=$(probe_get "streams\.stream\.${ord}\.tags\.DURATION")
    if [[ "$value" =~ ^([0-9]+):([0-9]{2}):([0-9]{2}(\.[0-9]+)?)$ ]]; then
        awk -v h="${BASH_REMATCH[1]}" -v m="${BASH_REMATCH[2]}" -v s="${BASH_REMATCH[3]}" \
            'BEGIN { printf "%.3f", h * 3600 + m * 60 + s }'
        return
    fi

    value=$(probe_field "$ord" duration)
    if [[ "$value" =~ ^[0-9]+(\.[0-9]+)?$ ]]; then
        echo "$value"
        return
    fi

    local frames rate
    frames=$(get_total_frames "$ord")
    rate=$(probe_field "$ord" r_frame_rate)
    if [[ "$frames" =~ ^[0-9]+$ && "$frames" -gt 0 && "$rate" =~ ^([0-9]+)/([0-9]+)$ && "${BASH_REMATCH[2]}" -gt 0 ]]; then
        awk -v f="$frames" -v num="${BASH_REMATCH[1]}" -v den="${BASH_REMATCH[2]}" \
            'BEGIN { printf "%.3f", f * den / num }'
    fi
}

# loudnorm reports -inf/nan for silent or malformed tracks; the encode pass
# rejects those values, so they must never reach the filter chain.
is_finite_number() {
    [[ "$1" =~ ^-?[0-9]+(\.[0-9]+)?$ ]]
}

# mov_text cannot be muxed into Matroska; returns the subtitle codec options
# with exactly those streams converted to srt and every other track copied.
subtitle_codec_flags() {
    local mode="$1" preferred_ord="$2" index=0 ord flags="-c:s copy"

    if [[ "$mode" == "all" ]]; then
        for ord in $(probe_ordinals subtitle); do
            if [[ "$(probe_field "$ord" codec_name)" == "mov_text" ]]; then
                flags="$flags -c:s:${index} srt"
            fi
            index=$((index + 1))
        done
    elif [[ -n "$preferred_ord" ]]; then
        if [[ "$(probe_field "$preferred_ord" codec_name)" == "mov_text" ]]; then
            flags="-c:s srt"
        fi
    fi
    echo "$flags"
}

# Compares the muxed output with the streams that went into it. An unknown
# source duration is not a failure: the mux has already produced the file.
duration_check() {
    local source="$1" output="$2"
    awk -v source="$source" -v output="$output" 'BEGIN {
        numeric = "^[0-9]+(\\.[0-9]+)?$"
        # The muxed file itself must always be probeable, whatever the source.
        if (output !~ numeric || output <= 0) { print "mismatch"; exit }
        if (source !~ numeric || source <= 0) { print "unknown"; exit }
        delta = source - output
        if (delta < 0) delta = -delta
        print (delta <= 2) ? "ok" : "mismatch"
    }'
}

# Longest duration among the streams that end up in the output. The container
# duration is not usable here: it can be set by a longer track (e.g. a second
# audio stream with trailing silence) that the mapping dropped.
mapped_source_duration() {
    local ord dur longest=""
    for ord in "${mapped_ords[@]}"; do
        [[ -n "$ord" ]] || continue
        dur=$(stream_duration "$ord")
        [[ -n "$dur" ]] || continue
        longest=$(awk -v a="$longest" -v b="$dur" 'BEGIN { print (a == "" || b > a) ? b : a }')
    done
    # No per-stream duration anywhere: fall back to the container's.
    echo "${longest:-$(probe_get 'format\.duration')}"
}

# mktemp files are 0600 and owned by the writer; squashing mounts may refuse
# the change, which must not fail the job.
match_source_permissions() {
    local target="$1"
    if ! chmod --reference="$INPUT_FILE" -- "$target" 2>/dev/null \
        && ! chmod "$OUTPUT_FILE_MODE" -- "$target" 2>/dev/null; then
        echo "STATUS:Could not set output file mode; keeping $(stat -c %a -- "$target")"
    fi
    if chown --reference="$INPUT_FILE" -- "$target" 2>/dev/null; then
        return 0
    fi
    if [[ -n "$PUID$PGID" ]] && chown "${PUID}:${PGID}" -- "$target" 2>/dev/null; then
        return 0
    fi
    echo "STATUS:Could not set output file owner; keeping $(stat -c %U:%G -- "$target")"
}

# --- MAIN CONVERSION LOGIC ---

# Encode in local TEMP_DIR when available. The caller holds the output lock.
output_dir="$(dirname "$OUTPUT_FILE")"
if [[ -e "$OUTPUT_FILE" || -L "$OUTPUT_FILE" ]]; then
    echo "ERROR:Conversion output already exists"
    exit 1
fi
if [[ -d "$TEMP_DIR" && -w "$TEMP_DIR" ]]; then
    temp_dir="$TEMP_DIR"
else
    temp_dir="$output_dir"
fi
work_dir=$(mktemp -d "${temp_dir}/conversion.XXXXXXXX") || exit 1
tmp_video="${work_dir}/video.tmp"
tmp_audio="${work_dir}/audio.tmp"
audio_log="${work_dir}/audio.log"
AUDIO_CMD_FILE="${work_dir}/audio.cmd"
LOUDNORM_JSON="${work_dir}/loudnorm.json"

# One ffprobe call for everything below, instead of once per field.
PROBE=$(ffprobe -v error \
    -show_entries "format=duration,start_time:stream=index,codec_type,codec_name,duration,width,height,nb_frames,r_frame_rate,start_time,color_transfer,color_primaries,color_space:stream_disposition=attached_pic:stream_tags=language,DURATION" \
    -of flat "$INPUT_FILE" 2>/dev/null)

if [[ -z "$PROBE" ]]; then
    echo "ERROR:Failed to probe input file"
    exit 1
fi

# The main video is the first stream that is not cover art; a cover image is an
# attached_pic video stream and is attached separately below.
select_main_video_ord() {
    local ord
    for ord in $(probe_ordinals video); do
        if [[ "$(probe_field "$ord" disposition.attached_pic)" != "1" ]]; then
            echo "$ord"
            return
        fi
    done
}

select_cover_ords() {
    local ord main
    main=$(select_main_video_ord)
    for ord in $(probe_ordinals video); do
        [[ "$ord" == "$main" ]] && continue
        [[ "$(probe_field "$ord" disposition.attached_pic)" == "1" ]] && echo "$ord"
    done
}

# A copied cover stream needs real frame dimensions; Matroska cannot mux an
# attached_pic stream that probes without them. Such a stream is skipped
# instead of copied into the video branch.
cover_has_dimensions() {
    local ord="$1" width height
    width=$(probe_field "$ord" width)
    height=$(probe_field "$ord" height)
    [[ "$width" =~ ^[1-9][0-9]*$ && "$height" =~ ^[1-9][0-9]*$ ]]
}

video_ord=$(select_main_video_ord)
if [[ -z "$video_ord" ]]; then
    echo "ERROR:No video stream found"
    exit 1
fi
# Mapped by stream index: the probe ordinal is that index for well-formed files.
video_map=$(probe_field "$video_ord" index)

# Cover art is a separate attached_pic stream. Matroska keeps it as an
# attachment, so it is extracted and attached at finalization instead of being
# encoded with the main video.
cover_map=""
cover_codecs=""
cover_count=0
cover_streams=0
cover_attach_args=()
for probe_ord in $(select_cover_ords); do
    if ! cover_has_dimensions "$probe_ord"; then
        echo "STATUS:Skipping attached cover image without usable dimensions"
        continue
    fi
    cover_count=$((cover_count + 1))
    case "$(probe_field "$probe_ord" codec_name)" in
        mjpeg) cover_ext=jpg; cover_mime=image/jpeg ;;
        png) cover_ext=png; cover_mime=image/png ;;
        gif) cover_ext=gif; cover_mime=image/gif ;;
        webp) cover_ext=webp; cover_mime=image/webp ;;
        bmp) cover_ext=bmp; cover_mime=image/bmp ;;
        tiff) cover_ext=tiff; cover_mime=image/tiff ;;
        *) cover_ext=""; cover_mime="" ;;
    esac
    cover_file=""
    if [[ -n "$cover_ext" ]]; then
        cover_file="${work_dir}/cover_${cover_count}.${cover_ext}"
        # Registered before the write so an interrupted extraction leaves no file.
        cover_files+=("$cover_file")
        if ! ffmpeg -v error -i "$INPUT_FILE" -map 0:$probe_ord -frames:v 1 -c copy -y "$cover_file" 2>/dev/null \
            || [[ ! -s "$cover_file" ]]; then
            rm -f -- "$cover_file"
            cover_file=""
        fi
    fi
    if [[ -n "$cover_file" ]]; then
        cover_attach_args+=("--attachment-name" "cover_${cover_count}.${cover_ext}" "--attachment-mime-type" "$cover_mime" "--attach-file" "$cover_file")
    else
        # Without a usable image file the stream is copied instead of lost.
        cover_streams=$((cover_streams + 1))
        cover_map="${cover_map} -map 0:${probe_ord}"
        cover_codecs="${cover_codecs} -c:v:${cover_streams} copy"
    fi
done
if [[ $cover_count -gt 0 ]]; then
    echo "STATUS:Copying ${cover_count} attached cover image(s)"
fi

TOTAL_FRAMES=$(get_total_frames "$video_ord")
echo "total_frames=$TOTAL_FRAMES"

video_codec=$(probe_field "$video_ord" codec_name)
is_av1=0
[[ "$video_codec" == "av1" ]] && is_av1=1
echo "STATUS:Detected video codec: $video_codec"

# --- HDR DETECTION ---
color_transfer=$(probe_field "$video_ord" color_transfer)
color_primaries=$(probe_field "$video_ord" color_primaries)
color_space=$(probe_field "$video_ord" color_space)

is_hdr=0
hdr_type=""
tc_value=""
color_trc_name=""

if [[ "$color_transfer" == "smpte2084" ]]; then
    is_hdr=1
    hdr_type="HDR10"
    tc_value=16
    color_trc_name="smpte2084"
elif [[ "$color_transfer" == "arib-std-b67" ]]; then
    is_hdr=1
    hdr_type="HLG"
    tc_value=18
    color_trc_name="arib-std-b67"
fi

# Check for Dolby Vision RPU side data
dv_profile=$(ffprobe -v error -select_streams v:0 \
    -show_entries stream_side_data=dv_profile \
    -of csv=p=0 "$INPUT_FILE" 2>/dev/null | head -1)

if [[ -n "$dv_profile" ]]; then
    echo "STATUS:Dolby Vision profile $dv_profile detected; RPU will be discarded, output color may not match the source"
    if [[ -z "$tc_value" ]]; then
        # Untagged base layer (e.g. profile 5) - leave metadata as detected.
        :
    else
        is_hdr=1
        hdr_type="DV"
    fi
fi

if [[ $is_hdr -eq 1 ]]; then
    echo "STATUS:HDR detected: $hdr_type (transfer=$color_transfer, primaries=$color_primaries)"
fi

# --- HDR METADATA EXTRACTION ---
mastering_display=""
content_light=""

if [[ $is_hdr -eq 1 && "$color_transfer" == "smpte2084" ]]; then
    echo "STATUS:Extracting HDR10 static metadata..."
    # Use -show_frames (not -show_entries frame=side_data_list) to get populated side data
    hdr_side_data=$(ffprobe -v quiet -select_streams v:0 \
        -show_frames -read_intervals "%+#1" \
        -print_format json "$INPUT_FILE" 2>/dev/null)

    if [[ -n "$hdr_side_data" ]]; then
        # Values are fractions like "34000/50000" - divide to get SVT-AV1's format.
        extract_frac() { echo "$hdr_side_data" | sed -n "s/.*\"$1\"[[:space:]]*:[[:space:]]*\"\([0-9]*\/[0-9]*\)\".*/\1/p" | head -1 | awk -F'/' '{printf "%.4f", $1/$2}'; }
        red_x=$(extract_frac red_x)
        red_y=$(extract_frac red_y)
        green_x=$(extract_frac green_x)
        green_y=$(extract_frac green_y)
        blue_x=$(extract_frac blue_x)
        blue_y=$(extract_frac blue_y)
        white_x=$(extract_frac white_point_x)
        white_y=$(extract_frac white_point_y)
        min_lum=$(extract_frac min_luminance)
        max_lum=$(extract_frac max_luminance)

        if [[ -n "$green_x" && -n "$green_y" && -n "$blue_x" && -n "$blue_y" && -n "$red_x" && -n "$red_y" && -n "$white_x" && -n "$white_y" && -n "$max_lum" && -n "$min_lum" ]]; then
            mastering_display="G(${green_x},${green_y})B(${blue_x},${blue_y})R(${red_x},${red_y})WP(${white_x},${white_y})L(${max_lum},${min_lum})"
            echo "STATUS:Mastering display: $mastering_display"
        fi

        # Extract content light level (unquoted integers in JSON)
        max_cll=$(echo "$hdr_side_data" | sed -n 's/.*"max_content"[[:space:]]*:[[:space:]]*\([0-9]*\).*/\1/p' | head -1)
        max_fall=$(echo "$hdr_side_data" | sed -n 's/.*"max_average"[[:space:]]*:[[:space:]]*\([0-9]*\).*/\1/p' | head -1)

        if [[ -n "$max_cll" && -n "$max_fall" ]]; then
            content_light="${max_cll},${max_fall}"
            echo "STATUS:Content light level: MaxCLL=$max_cll, MaxFALL=$max_fall"
        fi
    fi
fi

crop=""
if [[ $is_av1 -eq 0 && $SKIP_CROP -eq 0 ]]; then
    echo "STAGE:crop_detect"
    echo "STATUS:Detecting crop parameters..."

    duration=$(probe_get 'format\.duration')

    if [[ -n "$duration" && "$duration" != "N/A" ]]; then
        orig_width=$(probe_field "$video_ord" width)
        orig_height=$(probe_field "$video_ord" height)

        # Collect crop values by sampling at 8 points
        all_crops=""
        for percent in 10 20 30 40 50 60 70 80; do
            time=$(awk -v d="$duration" -v p="$percent" 'BEGIN { printf "%.0f", d * p / 100 }')

            crop_value=$(ffmpeg -hide_banner -ss $time -i "$INPUT_FILE" -t 3 -vf cropdetect=round=4 -an -f null - 2>&1 | grep -o 'crop=[0-9:]*' | tail -1)

            if [[ -n "$crop_value" ]]; then
                # Reject asymmetric bars - a real letterbox/pillarbox is centered
                symmetric=$(echo "$crop_value" | awk -F'[=:]' -v ow="$orig_width" -v oh="$orig_height" '{
                    w=$2; h=$3; x=$4; y=$5
                    dx = x - (ow - w - x); if (dx < 0) dx = -dx
                    dy = y - (oh - h - y); if (dy < 0) dy = -dy
                    print (dx <= 8 && dy <= 8) ? "yes" : "no"
                }')

                if [[ "$symmetric" == "yes" ]]; then
                    echo "STATUS:Sample ${percent}% (@${time}s): ${crop_value}"
                    all_crops="${all_crops}${crop_value}"$'\n'
                else
                    echo "STATUS:Sample ${percent}% (@${time}s): ${crop_value} (rejected, asymmetric - likely a dark scene)"
                fi
            else
                echo "STATUS:Sample ${percent}% (@${time}s): none"
            fi
        done

        # Find consensus: require 2 or more matching symmetric samples
        consensus=$(echo "$all_crops" | grep -v '^$' | sort | uniq -c | sort -rn | head -1)
        consensus_count=$(echo "$consensus" | awk '{print $1}')
        crop=$(echo "$consensus" | awk '{if ($1 >= 2) print $2}')

        echo "STATUS:Consensus: ${consensus_count:-0} matches for $(echo "$consensus" | awk '{print $2}')"

        if [[ -n "$crop" ]]; then
            crop_width=$(echo "$crop" | cut -d'=' -f2 | cut -d':' -f1)
            crop_height=$(echo "$crop" | cut -d'=' -f2 | cut -d':' -f2)

            # Skip crop if dimensions match original (no-op)
            if [[ "$crop_width" == "$orig_width" && "$crop_height" == "$orig_height" ]]; then
                echo "STATUS:No crop needed, dimensions unchanged (${orig_width}x${orig_height})"
                crop=""
            else
                echo "STATUS:Applying crop ${orig_width}x${orig_height} -> ${crop_width}x${crop_height} ($crop)"
            fi
        else
            echo "STATUS:No crop detected, encoding at original resolution"
        fi
    else
        echo "STATUS:Could not determine video duration, skipping crop detection"
    fi
fi

# --- VIDEO FILTER CHAIN ---
# Map MAX_HEIGHT to bounding box (long edge x short edge)
case "$MAX_HEIGHT" in
    720)  MAX_WIDTH=1280 ;;
    1080) MAX_WIDTH=1920 ;;
    2160) MAX_WIDTH=3840 ;;
    *)    MAX_WIDTH=1920; MAX_HEIGHT=1080 ;;
esac

scale_filter=""
if [[ $is_av1 -eq 0 ]]; then
    if [[ -n "$crop" ]]; then
        source_width=$(echo "$crop" | cut -d'=' -f2 | cut -d':' -f1)
        source_height=$(echo "$crop" | cut -d'=' -f2 | cut -d':' -f2)
    else
        source_width=$(probe_field "$video_ord" width)
        source_height=$(probe_field "$video_ord" height)
    fi

    if [[ -n "$source_width" && -n "$source_height" ]] && \
       [[ "$source_width" -gt "$MAX_WIDTH" || "$source_height" -gt "$MAX_HEIGHT" ]]; then
        scale_filter="scale=${MAX_WIDTH}:${MAX_HEIGHT}:force_original_aspect_ratio=decrease:force_divisible_by=2"
        echo "STATUS:Downscaling ${source_width}x${source_height} to fit ${MAX_WIDTH}x${MAX_HEIGHT}"
    fi
fi

# Build video filter string (skip entirely when copying the video stream,
# since a filter is incompatible with -c:v copy). It targets stream 0 only so a
# copied cover image is never fed through the filter graph.
vf_parts=""
[[ -n "$crop" ]] && vf_parts="$crop"
[[ -n "$scale_filter" ]] && { [[ -n "$vf_parts" ]] && vf_parts="${vf_parts},${scale_filter}" || vf_parts="$scale_filter"; }
if [[ $is_av1 -eq 0 ]]; then
    [[ -n "$vf_parts" ]] && vf_parts="${vf_parts},format=yuv420p10le" || vf_parts="format=yuv420p10le"
fi
vf=""
[[ -n "$vf_parts" ]] && vf="-filter:v:0 $vf_parts"

audio_streams=$(probe_stream_list audio)
preferred_audio=$(find_preferred_stream "$audio_streams" "$PREFERRED_AUDIO_LANGUAGES")
first_audio=$(first_stream "$audio_streams")
audio_idx="${preferred_audio:-$first_audio}"

# Silent films are valid sources: the audio branch is optional, the mode is not.
has_audio=0
audio_map=""
audio_indices=()
case "$AUDIO_TRACK_MODE" in
    preferred)
        if [[ -n "$audio_idx" ]]; then
            has_audio=1
            audio_map="-map 0:$audio_idx"
            audio_indices=("$audio_idx")
            echo "STATUS:Audio track mode: preferred (stream $audio_idx)"
        fi
        ;;
    all)
        if [[ -n "$audio_idx" ]]; then
            has_audio=1
            audio_map="-map 0:a"
            mapfile -t audio_indices <<< "$(awk -F',' 'NF && $1 != "" { print $1 }' <<< "$audio_streams")"
            echo "STATUS:Audio track mode: all (${#audio_indices[@]} track(s))"
        fi
        ;;
    *)
        echo "ERROR:Invalid AUDIO_TRACK_MODE '$AUDIO_TRACK_MODE' (expected preferred or all)"
        exit 1
        ;;
esac

if [[ $has_audio -eq 0 ]]; then
    echo "STATUS:No audio streams found; converting video only"
fi

subtitle_info=$(probe_stream_list subtitle)
sub_map=""
sub_codec="-c:s copy"
case "$SUBTITLE_TRACK_MODE" in
    preferred)
        preferred_sub=$(find_preferred_stream "$subtitle_info" "$PREFERRED_SUBTITLE_LANGUAGES")
        first_sub=$(first_stream "$subtitle_info")
        subtitle_idx="${preferred_sub:-$first_sub}"
        sub_ord=""
        [[ -n "$subtitle_idx" ]] && sub_ord=$(probe_ordinal_for_index subtitle "$subtitle_idx")
        [[ -n "$subtitle_idx" ]] && sub_map="-map 0:$subtitle_idx"
        echo "STATUS:Subtitle track mode: preferred${subtitle_idx:+ (stream $subtitle_idx)}"
        ;;
    all)
        sub_map="-map 0:s?"
        echo "STATUS:Subtitle track mode: all"
        ;;
    none)
        echo "STATUS:Subtitle track mode: none"
        ;;
    *)
        echo "ERROR:Invalid SUBTITLE_TRACK_MODE '$SUBTITLE_TRACK_MODE' (expected preferred, all, or none)"
        exit 1
        ;;
esac

# Subtitle streams are copied, except mov_text which cannot be muxed into MKV.
sub_codec=$(subtitle_codec_flags "$SUBTITLE_TRACK_MODE" "$sub_ord")
if [[ "$sub_codec" != "-c:s copy" ]]; then
    echo "STATUS:Subtitle codec mov_text incompatible with MKV, converting to srt"
fi

# Ordinals of the streams the output will carry, for mapped_source_duration.
mapped_ords=("$video_ord")
for mapped_audio_idx in "${audio_indices[@]}"; do
    mapped_ords+=("$(probe_ordinal_for_index audio "$mapped_audio_idx")")
done
if [[ "$SUBTITLE_TRACK_MODE" == "all" ]]; then
    for sub_ord_all in $(probe_ordinals subtitle); do
        mapped_ords+=("$sub_ord_all")
    done
elif [[ -n "$sub_ord" ]]; then
    mapped_ords+=("$sub_ord")
fi

# Only copy if input is AV1 AND no crop/scale needed
needs_filter=0
[[ -n "$crop" || -n "$scale_filter" ]] && needs_filter=1

color_flags=""
if [[ $is_av1 -eq 1 && $needs_filter -eq 0 ]]; then
    echo "STATUS:Video already AV1 with no filtering needed, copying video stream"
    video_params="-c:v copy"
else
    if [[ $is_av1 -eq 1 ]]; then
        echo "STATUS:Video is AV1 but filtering required (crop/scale), re-encoding"
    fi

    if [[ $is_hdr -eq 1 ]]; then
        hdr_svt="color-primaries=9:transfer-characteristics=${tc_value}:matrix-coefficients=9"

        # Add mastering display if available (HDR10, not HLG)
        if [[ -n "$mastering_display" ]]; then
            hdr_svt="${hdr_svt}:mastering-display=${mastering_display}"
        fi

        if [[ -n "$content_light" ]]; then
            hdr_svt="${hdr_svt}:content-light=${content_light}"
        fi

        if [[ -n "$SVT_PARAMS" ]]; then
            SVT_PARAMS="${SVT_PARAMS}:${hdr_svt}"
        else
            SVT_PARAMS="$hdr_svt"
        fi

        # ffmpeg-level color metadata flags
        color_flags="-color_primaries bt2020 -color_trc ${color_trc_name} -colorspace bt2020nc -color_range tv"
        echo "STATUS:HDR encoding params applied ($hdr_type)"
    fi

    # luminance-qp-bias reduces dark-scene blockiness; excluded for PQ/HDR10
    # since PQ's luma scale isn't comparable to SDR/HLG's.
    if [[ "$color_transfer" != "smpte2084" && "$SVT_PARAMS" != *"luminance-qp-bias="* ]]; then
        luma_svt="luminance-qp-bias=10"
        if [[ -n "$SVT_PARAMS" ]]; then
            SVT_PARAMS="${SVT_PARAMS}:${luma_svt}"
        else
            SVT_PARAMS="$luma_svt"
        fi
    fi

    svt_params_arg=""
    if [[ -n "$SVT_PARAMS" ]]; then
        svt_params_arg="-svtav1-params $SVT_PARAMS"
    fi
    video_params="-c:v libsvtav1 -preset $PRESET -crf $CRF -g 225 $svt_params_arg"
fi

# --- AUDIO MEASUREMENT + ENCODE (branch A) ---
# Two-pass loudnorm, run alongside the much slower branch V.
TARGET_I="-20"
TARGET_TP="-2"
TARGET_LRA="13"

# fd 3 is a handle to the real stdout, so branch A can still report STATUS:
# lines while its own stdout (raw ffmpeg output) goes to $audio_log instead.
exec 3>&1

measure_and_encode_audio() {
    local af_filter="" filter_idx=0 idx normalized_count=0

    for idx in "${audio_indices[@]}"; do
        nice -n 10 ffmpeg -hide_banner -i "$INPUT_FILE" -map 0:$idx \
            -af "aformat=channel_layouts=stereo,loudnorm=I=${TARGET_I}:TP=${TARGET_TP}:LRA=${TARGET_LRA}:linear=true:print_format=json" \
            -vn -sn -dn -f null - 2> "$LOUDNORM_JSON" > /dev/null

        MEASURED_I=$(sed -n 's/.*"input_i"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$LOUDNORM_JSON" 2>/dev/null | head -1)
        MEASURED_TP=$(sed -n 's/.*"input_tp"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$LOUDNORM_JSON" 2>/dev/null | head -1)
        MEASURED_LRA=$(sed -n 's/.*"input_lra"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$LOUDNORM_JSON" 2>/dev/null | head -1)
        MEASURED_THRESH=$(sed -n 's/.*"input_thresh"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$LOUDNORM_JSON" 2>/dev/null | head -1)
        TARGET_OFFSET=$(sed -n 's/.*"target_offset"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$LOUDNORM_JSON" 2>/dev/null | head -1)

        rm -f "$LOUDNORM_JSON"

        if [[ -z "$MEASURED_I" || -z "$MEASURED_TP" || -z "$MEASURED_LRA" || -z "$MEASURED_THRESH" || -z "$TARGET_OFFSET" ]]; then
            echo "STATUS:Failed to parse loudnorm measurements for stream $idx" >&3
            return 1
        fi

        if ! is_finite_number "$MEASURED_I" || ! is_finite_number "$MEASURED_TP" \
            || ! is_finite_number "$MEASURED_LRA" || ! is_finite_number "$MEASURED_THRESH" \
            || ! is_finite_number "$TARGET_OFFSET"; then
            echo "STATUS:Audio stream $idx loudnorm measurement is not finite (I:${MEASURED_I} TP:${MEASURED_TP} LRA:${MEASURED_LRA}); encoding it without normalization" >&3
            # Keep the stereo downmix; only the normalization pass is skipped.
            af_filter="${af_filter} -filter:a:${filter_idx} aformat=channel_layouts=stereo"
            # The stream keeps its output position, so later tracks' filter indices stay aligned.
            filter_idx=$((filter_idx + 1))
            continue
        fi

        echo "STATUS:Audio stream $idx measurements - I:${MEASURED_I} LUFS, TP:${MEASURED_TP} dBTP, LRA:${MEASURED_LRA} LU" >&3

        af_filter="${af_filter} -filter:a:${filter_idx} aformat=channel_layouts=stereo,loudnorm=I=${TARGET_I}:TP=${TARGET_TP}:LRA=${TARGET_LRA}:linear=true:measured_I=${MEASURED_I}:measured_TP=${MEASURED_TP}:measured_LRA=${MEASURED_LRA}:measured_thresh=${MEASURED_THRESH}:offset=${TARGET_OFFSET}"
        normalized_count=$((normalized_count + 1))
        filter_idx=$((filter_idx + 1))
    done

    echo "STATUS:Audio: two-pass normalization on ${normalized_count} of ${#audio_indices[@]} track(s) (target: ${TARGET_I} LUFS, ${TARGET_TP} dBTP, ${TARGET_LRA} LU)" >&3

    local ffmpeg_cmd_a="ffmpeg -i \"$INPUT_FILE\" $audio_map -map_chapters -1 -vn -sn -dn $af_filter -c:a libopus -b:a $AUDIO_BITRATE -f matroska -y \"$tmp_audio\""
    echo "$ffmpeg_cmd_a" > "$AUDIO_CMD_FILE"

    # Not echoed: a long line could exceed PIPE_BUF and interleave on fd 3.
    echo "STATUS:CMD (audio): audio encode starting (${#audio_indices[@]} track(s))" >&3

    # Branch V already carries the chapters; mkvmerge would double them.
    local audio_start
    audio_start=$(date +%s)

    nice -n 10 ffmpeg -v error -i "$INPUT_FILE" $audio_map -map_chapters -1 -vn -sn -dn \
        $af_filter \
        -c:a libopus -b:a "$AUDIO_BITRATE" \
        -f matroska -y "$tmp_audio"
    local rc=$?

    if [[ $rc -eq 0 ]]; then
        local audio_elapsed=$(( $(date +%s) - audio_start ))
        local audio_size
        audio_size=$(du -h "$tmp_audio" 2>/dev/null | cut -f1)
        echo "STATUS:Audio encode complete: ${#audio_indices[@]} track(s), ${AUDIO_BITRATE}, ${audio_elapsed}s, ${audio_size:-unknown size}" >&3
    fi

    return $rc
}

# --- ENCODING (branch V + branch A, concurrent) ---

echo "STAGE:encoding"
echo "STATUS:Encoding video and audio concurrently..."

# Build the video-branch ffmpeg command (stored in MKV metadata for reproducibility)
# Fonts and cover files travel with the subtitles as wrapped attachments.
FFMPEG_CMD_V="ffmpeg -i \"$INPUT_FILE\" -map 0:$video_map -map 0:t?${cover_map} $sub_map -an -dn $vf $video_params $color_flags $sub_codec $cover_codecs -c:t copy -f matroska -y \"$tmp_video\""
echo "CMD:$FFMPEG_CMD_V"

# Branch V: video (+ subtitles + attachments). The only process permitted to
# write to the wrapper's own stdout - its -progress output drives the progress bar.
nice -n 10 ffmpeg -v quiet -progress - -nostats \
    -i "$INPUT_FILE" \
    -map 0:$video_map -map 0:t? $cover_map $sub_map -an -dn \
    $vf \
    $video_params \
    $color_flags \
    $sub_codec \
    $cover_codecs \
    -c:t copy \
    -f matroska -y "$tmp_video" 2>&1 &
pid_v=$!

# Branch A: audio measurement + encode, fully redirected to a log file so it
# can't leak a stray line into branch V's progress output.
if [[ $has_audio -eq 1 ]]; then
    { measure_and_encode_audio; } > "$audio_log" 2>&1 &
    pid_a=$!

    # Fail fast: stop the other branch as soon as either one fails, rather than
    # waiting out its full encode first. wait -n needs bash >= 5.1.
    wait -n $pid_v $pid_a
    first_rc=$?
    if [[ $first_rc -ne 0 ]]; then
        trap '' SIGTERM SIGINT
        kill_all
    fi

    wait $pid_v
    rc_v=$?
    wait $pid_a
    rc_a=$?
else
    wait $pid_v
    rc_v=$?
    rc_a=0
fi

if [[ $rc_v -ne 0 || $rc_a -ne 0 ]]; then
    [[ $rc_v -ne 0 ]] && echo "ERROR:Video encoding failed"
    if [[ $rc_a -ne 0 ]]; then
        echo "ERROR:Audio encoding failed"
        if [[ -f "$audio_log" ]]; then
            while IFS= read -r line; do echo "STATUS:$line"; done < "$audio_log"
        fi
    fi
    # Disarm first: pkill -g $$ also hits this script and re-enters cleanup().
    trap '' SIGTERM SIGINT
    kill_all
    rm -f "$tmp_video" "$tmp_audio" "$audio_log" "$AUDIO_CMD_FILE"
    exit 1
fi

FFMPEG_CMD_A=$(cat "$AUDIO_CMD_FILE" 2>/dev/null)
[[ $has_audio -eq 0 ]] && FFMPEG_CMD_A="no audio stream in source"
rm -f "$AUDIO_CMD_FILE" "$audio_log"

# --- FINALIZATION ---

echo "STAGE:finalizing"
echo "STATUS:Finalizing output file with correct metadata..."

# Neither branch seeks, so start times survive and mkvmerge needs no realignment.

# Global tags XML: embeds both branches' ffmpeg commands for reproducibility
# and the job identity so a competing node can recognise its own output.
TAGS_XML=$(mktemp)
FFMPEG_CMD_XML_V=$(printf '%s' "$FFMPEG_CMD_V" | sed 's/&/\&amp;/g; s/</\&lt;/g; s/>/\&gt;/g; s/"/\&quot;/g')
FFMPEG_CMD_XML_A=$(printf '%s' "$FFMPEG_CMD_A" | sed 's/&/\&amp;/g; s/</\&lt;/g; s/>/\&gt;/g; s/"/\&quot;/g')
JOB_ID_XML=$(printf '%s' "$CONVERSION_JOB_ID" | sed 's/&/\&amp;/g; s/</\&lt;/g; s/>/\&gt;/g; s/"/\&quot;/g')
printf '<?xml version="1.0" encoding="UTF-8"?>\n<Tags>\n  <Tag>\n    <Simple>\n      <Name>ENCODER_SETTINGS</Name>\n      <String>%s\n%s</String>\n    </Simple>\n  </Tag>\n  <Tag>\n    <Simple>\n      <Name>CONVERSION_JOB_ID</Name>\n      <String>%s</String>\n    </Simple>\n  </Tag>\n</Tags>\n' "$FFMPEG_CMD_XML_V" "$FFMPEG_CMD_XML_A" "$JOB_ID_XML" > "$TAGS_XML"

# Use mkvmerge to join the branches, calculate BPS tags, and embed encoding metadata
pending_output=$(mktemp "${output_dir}/.$(basename "$OUTPUT_FILE").XXXXXXXX.tmp") || exit 1
mux_inputs=("$tmp_video")
[[ $has_audio -eq 1 ]] && mux_inputs+=("$tmp_audio")
mkvmerge -o "$pending_output" --global-tags "$TAGS_XML" "${cover_attach_args[@]}" "${mux_inputs[@]}" >/dev/null 2>&1
mkvmerge_status=$?
rm -f "$TAGS_XML" "$tmp_video" "$tmp_audio"
match_source_permissions "$pending_output"

output_duration=$(ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "$pending_output" 2>/dev/null)
source_duration=$(mapped_source_duration)
duration_state=$(duration_check "$source_duration" "$output_duration")
if [[ $mkvmerge_status -gt 1 || ! -s "$pending_output" ]]; then
    echo "STATUS:mkvmerge failed (exit status $mkvmerge_status)"
    echo "ERROR:Failed to finalize output file"
    exit 1
fi
if [[ "$duration_state" == "unknown" ]]; then
    echo "STATUS:Source duration is unknown (output ${output_duration:-unknown}s); keeping the muxed file"
elif [[ "$duration_state" != "ok" ]]; then
    echo "STATUS:Duration mismatch after mux: mapped source ${source_duration:-unknown}s vs output ${output_duration:-unknown}s"
    echo "ERROR:Failed to finalize output file"
    exit 1
fi
if ! ln -- "$pending_output" "$OUTPUT_FILE"; then
    echo "STATUS:Could not link the muxed file into place"
    echo "ERROR:Failed to finalize output file"
    exit 1
fi
echo "STAGE:complete"
echo "STATUS:Conversion complete"
exit 0
