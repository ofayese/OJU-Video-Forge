#!/bin/sh
set -u
cd "${ARTIFACT_ROOT:-/artifacts}" || exit 1
MP4=d61b1186-ce12-4d93-8bd2-39056f021705/cf8dcd4d-1d74-418f-a9f9-18a227dc8f9f/video.mp4
WAV=d61b1186-ce12-4d93-8bd2-39056f021705/223fb130-5f38-45b7-a386-ed4015fbf5a8/narration.wav

echo "===== MP4 audio: volumedetect ====="
ffmpeg -nostdin -hide_banner -i "$MP4" -map 0:a:0 -af volumedetect -f null /dev/null 2>&1 | grep -iE "mean_volume|max_volume|Duration|Audio:"

echo "===== WAV: volumedetect ====="
ffmpeg -nostdin -hide_banner -i "$WAV" -af volumedetect -f null /dev/null 2>&1 | grep -iE "mean_volume|max_volume|Duration|Audio:"

echo "===== WAV: silence intervals (> -50 dBFS, 0.5s) ====="
ffmpeg -nostdin -hide_banner -i "$WAV" -af silencedetect=noise=-50dB:d=0.5 -f null /dev/null 2>&1 | grep -i silence

echo "===== WAV: per-10s RMS level (dB) ====="
for t in 0 10 20 30 35 40 50 60 70 80 85; do
  L=$(ffmpeg -nostdin -hide_banner -ss $t -t 10 -i "$WAV" -af "astats=metadata=1:reset=0" -f null /dev/null 2>&1 | grep -i "RMS level dB" | tail -1 | awk '{print $NF}')
  echo "  t=${t}s RMS_dB=${L:-n/a}"
done

echo "===== MP4: audio stream size vs video stream size ====="
ffprobe -v error -select_streams a:0 -show_entries stream=nb_frames,start_time,duration -of default=noprint_wrappers=1 "$MP4"
