#!/bin/sh
# Read-only audio/video verification of the located 90s narrated deliverable.
set -u
cd "${ARTIFACT_ROOT:-/artifacts}" || exit 1

MP4=d61b1186-ce12-4d93-8bd2-39056f021705/cf8dcd4d-1d74-418f-a9f9-18a227dc8f9f/video.mp4
WAV=d61b1186-ce12-4d93-8bd2-39056f021705/223fb130-5f38-45b7-a386-ed4015fbf5a8/narration.wav

echo "===== ffprobe: final MP4 ====="
ffprobe -v error -show_entries format=duration,size,format_name -show_entries stream=index,codec_type,codec_name,width,height,r_frame_rate,sample_rate,channels,duration,bit_rate -of default=noprint_wrappers=0 "$MP4"

echo "===== ffprobe: narration.wav (registered) ====="
ffprobe -v error -show_entries format=duration,size,format_name -show_entries stream=index,codec_type,codec_name,sample_rate,channels,duration,bit_rate -of default=noprint_wrappers=0 "$WAV"

echo "===== MP4 audio stream decoded loudness (measured non-silence) ====="
ffmpeg -nostdin -v error -i "$MP4" -map 0:a:0 -af volumedetect -f null - 2>&1

echo "===== MP4 audio stream: silence intervals (> -50 dBFS for 0.5s) ====="
ffmpeg -nostdin -v info -i "$MP4" -map 0:a:0 -af silencedetect=noise=-50dB:d=0.5 -f null - 2>&1 | grep -i silence | head -40

echo "===== WAV decoded loudness (same meter for comparison) ====="
ffmpeg -nostdin -v error -i "$WAV" -af volumedetect -f null - 2>&1
