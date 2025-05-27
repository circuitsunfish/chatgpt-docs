#!/bin/zsh

# Check if a project name or path was provided
if [ -z "$1" ]; then
  echo "Usage: ./init-threadbloom.sh <project-folder-name | .>"
  exit 1
fi

# Determine if we're working in-place
if [[ "$1" == "." ]]; then
  TARGET_DIR=$(pwd)
  PROJECT_NAME=$(basename "$TARGET_DIR")
  echo "🌱 Initializing in current directory: $PROJECT_NAME"
else
  PROJECT_NAME=$1
  TARGET_DIR="./$PROJECT_NAME"
  echo "🌱 Creating project folder: $TARGET_DIR"
  mkdir -p "$TARGET_DIR"
fi

# Create directories
mkdir -p "$TARGET_DIR"/{seed-notes,thread-pins,weave/images,blooms/{sketches,build-notes,speculative-writeups}}

# Create README and placeholder files
cat << EOF > "$TARGET_DIR/README.md"
# $PROJECT_NAME

A research & design project scaffolded with the Threadbloom method.

Follow the flow:
1. 🌱 Seed – capture the spark
2. 🔖 Pin – define scope
3. 🧵 Weave – gather research and thoughts
4. 🌼 Bloom – design, write, build

EOF

cat << EOF > "$TARGET_DIR/seed-notes/README.md"
# Seed Notes

Capture your initial ideas, inspirations, and emotional grounding here.
EOF

cat << EOF > "$TARGET_DIR/thread-pins/README.md"
# Thread Pins

Track your current focus, limits, and revisit windows.
EOF

cat << EOF > "$TARGET_DIR/weave/findings.md"
# Findings

Dump links, images, quotes, and scraps here as you go.
EOF

cat << EOF > "$TARGET_DIR/weave/maker-links.md"
# Maker Links

List of relevant creators, forums, or builds.
EOF

cat << EOF > "$TARGET_DIR/weave/materials-research.md"
# Materials Research

Specs and safety notes for physical materials you’re considering.
EOF

cat << EOF > "$TARGET_DIR/blooms/README.md"
# Blooms

Ideas taking form — sketches, builds, or speculative writeups.
EOF

echo "✅ Project scaffolded in: $TARGET_DIR"

