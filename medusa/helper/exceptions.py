# coding=utf-8

from __future__ import unicode_literals

from six import text_type


def ex(e):
    """
    :param e: The exception to convert into a unicode string
    :return: A unicode string from the exception text if it exists
    """
    message = ''
    if not e or not e.args:
        return message

    for arg in e.args:
        if arg is not None:
            if isinstance(arg, text_type):
                fixed_arg = arg
            else:
                try:
                    fixed_arg = 'Error: {0!r}'.format(arg)
                except Exception:
                    fixed_arg = None

            if fixed_arg:
                if not message:
                    message = fixed_arg
                else:
                    try:
                        message = '{0}: {1}'.format(message, fixed_arg)
                    except UnicodeDecodeError:
                        message = '{0}: {1}'.format(
                            text_type(message, errors='replace'),
                            text_type(fixed_arg, errors='replace'))

    return message


class ApplicationException(Exception):
    """
    Generic Application Exception - should never be thrown, only sub-classed
    """


class AuthException(ApplicationException):
    """
    Authentication information is incorrect
    """


class ShowActionException(ApplicationException):
    """An error from looking up or acting on a show."""

    default_message = 'Show action failed'

    def __str__(self):
        """Format the action message and the lookup identifiers for display."""
        if self.args and isinstance(self.args[-1], tuple) and len(self.args[-1]) == 2:
            indexer_id, series_id = self.args[-1]
            message = self.args[0] if len(self.args) > 1 else self.default_message
            return f'{message} (indexer {indexer_id}, series {series_id})'
        return super().__str__()


class CantFindShowException(ShowActionException):
    """A library lookup could not resolve a single show."""


class CantRefreshShowException(ShowActionException):
    """
    The show can't be refreshed right now
    """


class CantRemoveShowException(ShowActionException):
    """
    The show can't be removed right now
    """


class CantUpdateShowException(ShowActionException):
    """
    The show can't be updated right now
    """


class EpisodeDeletedException(ApplicationException):
    """
    This episode has been deleted
    """


class EpisodeNotFoundException(ApplicationException):
    """
    The episode wasn't found on the Indexer
    """


class EpisodePostProcessingFailedException(ApplicationException):
    """
    The episode post-processing failed
    """


class EpisodePostProcessingNotAnUpgradeException(EpisodePostProcessingFailedException):
    """
    The file was not post-processed because the existing episode file is at least as good.

    This is a failure to process the file, but it is not a failed download. The episode that is
    already in the library must not be marked as failed and searched for again.
    """


class EpisodePostProcessingUnidentifiedException(EpisodePostProcessingFailedException):
    """
    The file could not be matched to an episode, e.g. a creditless opening/ending or other extra.

    This is a failure to process the file, but it is not a failed download. Failed download handling
    would parse the release or folder name and could mark a whole season as failed.
    """


class EpisodePostProcessingAbortException(ApplicationException):
    """
    The episode post-processing aborted.

    Meaning we should not fail the postprocess and atempt to snatch a new one.
    """


class EpisodePostProcessingPostponedException(ApplicationException):
    """
    The episode post-processing delayed.

    Meaning we abort the postprocess and not update the client status if applicable.
    """


class FailedPostProcessingFailedException(ApplicationException):
    """
    The failed post-processing failed
    """


class MultipleEpisodesInDatabaseException(ApplicationException):
    """
    Multiple episodes were found in the database! The database must be fixed first
    """


class MultipleShowsInDatabaseException(ApplicationException):
    """
    Multiple shows were found in the database! The database must be fixed first
    """


class MultipleShowObjectsException(CantFindShowException):
    """
    Multiple objects for the same show were found! Something is very wrong
    """

    default_message = 'Multiple shows match'


class NoNFOException(ApplicationException):
    """
    No NFO was found
    """


class ShowDirectoryNotFoundException(ApplicationException):
    """
    The show directory was not found
    """


class ShowNotFoundException(ApplicationException):
    """
    The show wasn't found on the Indexer
    """


class AnidbAdbaConnectionException(Exception):
    """
    Connection exceptions raised while trying to communicate with the Anidb UDP api.

    More info on the api: https://wiki.anidb.net/w/API.
    """


class CantUpdateRecommendedShowsException(Exception):
    """The recommended show update could not be started."""


class DownloadClientConnectionException(Exception):
    """Connection exception raised while trying to communicate with the client api."""


class DownloadClientSubmissionConnectionError(DownloadClientConnectionException):
    """A connection failure prevented confirmation of a download submission."""


class DownloadClientSubmissionTimeout(Exception):
    """The client did not confirm whether a download submission was accepted."""
