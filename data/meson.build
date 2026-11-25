icon_name = 'fungus-launcher'

fungus_launcher_desktop = configure_file(
  input: 'fungus-launcher.desktop.in',
  output: 'fungus-launcher.desktop',
  configuration: {
    'ICON': icon_name,
    'EXEC': 'fungus-launcher',
  }
)

fungus_proton_manager_desktop = configure_file(
  input: 'proton-manager.desktop.in',
  output: 'fungus-proton-manager.desktop',
  configuration: {
    'ICON': icon_name,
  }
)

# No entry for the fungus-run entry point (CLEANUP.md 6.5).  A desktop entry
# needs a complete command line, and launching the runner with no --game exits
# with an argparse usage error; the entry was NoDisplay=true, so nothing could
# reach it anyway.  Game shortcuts are generated at runtime by
# fungus/shortcuts.py with 'Exec=fungus-run --game <gameid>'.

install_data(
  fungus_launcher_desktop,
  fungus_proton_manager_desktop,
  install_dir: get_option('datadir') / 'applications'
)
