conf_data = configuration_data()
conf_data.set('VERSION', pkg_version)
conf_data.set('RELEASE', release)

configure_file(
  input: 'constants.py',
  output: 'constants.py',
  configuration: conf_data,
  install: true,
  install_dir: py.get_install_dir() / 'fungus',
)

py.install_sources(
  '__init__.py',
  'add_game_dialog.py',
  'app.py',
  'cli.py',
  'config_manager.py',
  'dark_theme.py',
  'dialogs.py',
  'dispatcher.py',
  'game_launcher.py',
  'game_model.py',
  'logger.py',
  'main_window.py',
  'path_manager.py',
  'run_manager.py',
  'proton_manager.py',
  'settings_dialog.py',
  'shortcuts.py',
  'splash_window.py',
  'ui_helpers.py',
  'umu_manager.py',
  'utils.py',
  'utils_pure.py',
  subdir: 'fungus',
)
