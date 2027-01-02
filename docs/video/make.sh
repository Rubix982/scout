#!/bin/sh
# Scout's video, in one command: builds data.js from the public copy's data, uses the real page and keeps
# pictures of it (screens/), runs the checks, films it and writes the
# poster. Usually run as `make video PATTERNBOOK=../style`.
#   docs/video/make.sh /path/to/patternbook [film|check|storyboard]
# storyboard: a still at the end of every beat (out/storyboard/), in seconds. check: every text and story check without
# filming (out/check/report.md). film: the same checks on the finished video
# (out/report.md), with video.mp4 and poster.png.
# Needs patternbook (github.com/Rubix982/patternbook) with node, ffmpeg and its headless Chrome, and a built _site (make page).
set -eu
pb=${1:?"give the path to patternbook"}; what=${2:-film}
cd "$(dirname "$0")/../.."
v=docs/video; SIZE=1080x1350; SECS=45-90
{ echo "// Copied from patternbook (github.com/Rubix982/patternbook, video/lib/timeline.js) by make.sh."; cat "$pb/video/lib/timeline.js"; } > "$v/timeline.js"
.venv/bin/python "$v/data.py" _site
node "$v/screens.mjs" _site
case "$what" in
  storyboard) node "$pb/video/storyboard.mjs" "$v/index.html" --size $SIZE --out "$v/out/storyboard" ;;
  check) node "$pb/video/make.mjs" "$v/index.html" --size $SIZE --secs $SECS --out "$v/out/check" --text ;;
  film)
    node "$pb/video/make.mjs" "$v/index.html" --size $SIZE --secs $SECS --out "$v/out"
    node "$pb/video/render.mjs" "$v/index.html" --size $SIZE --stills poster --out "$v/out/poster.mp4" >/dev/null
    mv "$v/out/stills/poster.png" "$v/out/poster.png"
    ls -l "$v/out/video.mp4" "$v/out/poster.png" ;;
esac
