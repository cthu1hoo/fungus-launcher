metainfo_file = 'faugus-launcher.metainfo.xml'

install_data(
  metainfo_file,
  install_dir: get_option('datadir') / 'metainfo',
)

icon_name = 'faugus-launcher'

faugus_launcher_desktop = configure_file(
  input: 'faugus-launcher.desktop.in',
  output: 'faugus-launcher.desktop',
  configuration: {
    'ICON': icon_name,
    'EXEC': 'faugus-launcher',
  }
)

faugus_proton_manager_desktop = configure_file(
  input: 'proton-manager.desktop.in',
  output: 'faugus-proton-manager.desktop',
  configuration: {
    'ICON': icon_name,
  }
)

faugus_run_desktop = configure_file(
  input: 'run.desktop.in',
  output: 'faugus-run.desktop',
  configuration: {
    'ICON': icon_name,
  }
)

faugus_shortcut_desktop = configure_file(
  input: 'shortcut.desktop.in',
  output: 'faugus-shortcut.desktop',
  configuration: {
    'ICON': icon_name,
  }
)

install_data(
  faugus_launcher_desktop,
  faugus_proton_manager_desktop,
  faugus_run_desktop,
  faugus_shortcut_desktop,
  install_dir: get_option('datadir') / 'applications'
)
