#!/bin/sh
# Writes outputs/<name>.json and its review note. A failed run leaves the previous pair alone.
name=$(basename "$1")
name=${name%.*}
output="outputs/$name.json"
note="outputs/review/$name.txt"

if .venv/bin/python -m change_order "$1" > "$output.tmp" 2> "$note.tmp"; then
	mv "$output.tmp" "$output"
	mv "$note.tmp" "$note"
	echo "$output"
else
	cat "$note.tmp" >&2
	rm -f "$output.tmp" "$note.tmp"
	exit 1
fi
