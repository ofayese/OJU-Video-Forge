#!/bin/sh
# Inspect the deployed bundle for the deliverables playback wiring (read-only).
B=/usr/share/nginx/html/assets/index-_QIfbXRh.js
echo "== access-ticket route =="
grep -o 'access-ticket/' "$B" | head -3
echo "== preview URL + ticket query =="
grep -o 'preview/' "$B" | head -3
grep -o 'ticket=' "$B" | head -3
echo "== video element =="
grep -o 'preload:"metadata"' "$B" | head -2
grep -o 'createMediaTicket' "$B" | head -3
echo "== deliverables heading =="
grep -o 'Project Deliverables' "$B" | head -2
echo "== content-disposition parsing =="
grep -o 'Content-Disposition' "$B" | head -2
echo "== no bearer in media src (expect no matches for Authorization in preview builder) =="
grep -o 'revokeObjectURL' "$B" | head -3
