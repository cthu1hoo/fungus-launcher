conf_data = configuration_data()
conf_data.set('VERSION', pkg_version)
conf_data.set('RELEASE', release)

configure_file(
  input: 'constants.py',
  output: 'constants.py',
  configuration: conf_data,
  install: true,
  install_dir: py.get_install_dir() / 'faugus',
)

py.install_sources(
  '__init__.py',
  'add_game_dialog.py',
  'app.py',
  'config_manager.py',
  'dark_theme.py',
  'dialogs.py',
  'game_model.py',
  'language_config.py',
  'main_window.py',
  'path_manager.py',
  'process_manager.py',
  'run_manager.py',
  'settings_dialog.py',
  'umu_manager.py',
  'utils.py',
  subdir: 'faugus',
)
