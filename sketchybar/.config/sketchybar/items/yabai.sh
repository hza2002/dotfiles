#!/bin/bash

yabai=(
  icon.width=0
  label.width=0
  script="$PLUGIN_DIR/yabai.sh"
  icon.font="$FONT_ICON:Bold:16.0"
  associated_display=active
  # Native fullscreen hides the bar while its Space receives the window.
  updates=on
)

sketchybar --add event window_focus                   \
           --add item yabai left                      \
           --set yabai "${yabai[@]}"                  \
           --subscribe yabai window_focus             \
                             system_woke              \
                             space_windows_change     \
                             mouse.clicked
