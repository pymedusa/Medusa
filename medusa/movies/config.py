"""Movie credential hooks for Medusa's existing configuration lifecycle."""

from medusa import app, config, helpers


def load_token(configuration):
    """Read a censored movie credential using the application's encryption version."""
    return config.check_setting_str(configuration, 'General', 'movie_tmdb_token', '', censor_log='low', encrypted=True)


def save_token(configuration):
    """Add the movie credential to a configuration being saved by the application."""
    configuration['General']['movie_tmdb_token'] = helpers.encrypt(app.MOVIE_TMDB_TOKEN, app.ENCRYPTION_VERSION)
