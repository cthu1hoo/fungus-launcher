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

fungus_run_desktop = configure_file(
  input: 'run.desktop.in',
  output: 'fungus-run.desktop',
  configuration: {
    'ICON': icon_name,
  }
)

install_data(
  fungus_launcher_desktop,
  fungus_proton_manager_desktop,
  fungus_run_desktop,
  install_dir: get_option('datadir') / 'applications'
)
