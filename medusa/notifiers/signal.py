"""Send Signal notifications through a locally installed signal-cli."""

import logging
import subprocess

from medusa import app, common
from medusa.logger.adapters.style import BraceAdapter

log = BraceAdapter(logging.getLogger(__name__))
log.logger.addHandler(logging.NullHandler())


class Notifier:
    """Notify registered Signal recipients using an existing local account."""

    def notify_snatch(self, title, message, **kwargs):
        """Notify when a download starts."""
        if app.SIGNAL_NOTIFY_ONSNATCH:
            self._notify(title, message)

    def notify_download(self, ep_obj):
        """Notify when a download finishes."""
        if app.SIGNAL_NOTIFY_ONDOWNLOAD:
            self._notify(common.notifyStrings[common.NOTIFY_DOWNLOAD], ep_obj.pretty_name_with_quality())

    def notify_subtitle_download(self, ep_obj, lang):
        """Notify when subtitles are downloaded."""
        if app.SIGNAL_NOTIFY_ONSUBTITLEDOWNLOAD:
            self._notify(common.notifyStrings[common.NOTIFY_SUBTITLE_DOWNLOAD],
                         '{0}: {1}'.format(ep_obj.pretty_name(), lang))

    def notify_git_update(self, new_version='??'):
        """Notify when Medusa is updated."""
        self._notify(common.notifyStrings[common.NOTIFY_GIT_UPDATE],
                     common.notifyStrings[common.NOTIFY_GIT_UPDATE_TEXT] + new_version)

    def notify_login(self, ipaddress=''):
        """Notify when a user logs in."""
        self._notify(common.notifyStrings[common.NOTIFY_LOGIN],
                     common.notifyStrings[common.NOTIFY_LOGIN_TEXT].format(ipaddress))

    def test_notify(self, executable=None, account=None, recipients=None, config_dir=None):
        """Test supplied settings even when the notifier is disabled."""
        return self._notify('Test notification', 'This is a test notification from Medusa',
                            executable, account, recipients, config_dir, force=True)

    def _notify(self, title, message, executable=None, account=None, recipients=None, config_dir=None, force=False):
        if not app.USE_SIGNAL and not force:
            return False, 'Signal notifications are disabled.'

        executable = (app.SIGNAL_EXECUTABLE if executable is None else executable).strip()
        account = (app.SIGNAL_ACCOUNT if account is None else account).strip()
        recipients = app.SIGNAL_RECIPIENTS if recipients is None else recipients
        config_dir = (app.SIGNAL_CONFIG_DIR if config_dir is None else config_dir).strip()
        recipients = [recipient.strip() for recipient in recipients.split(',') if recipient.strip()]
        if not executable or not account or not recipients:
            return False, 'Please configure the signal-cli executable, sender account and recipients.'
        if any(recipient.startswith('-') for recipient in recipients):
            return False, 'Signal recipients must not start with a dash.'

        command = [executable]
        if config_dir:
            command.extend(['--config', config_dir])
        command.extend(['--account', account, 'send', '--message-from-stdin'])
        command.extend(recipients)
        try:
            subprocess.run(command, input='{0}: {1}'.format(title, message), encoding='utf-8',
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=30)
        except subprocess.TimeoutExpired:
            result = 'signal-cli timed out after 30 seconds.'
        except subprocess.CalledProcessError as error:
            result = 'signal-cli exited with status {0}. Check the account and recipient settings.'.format(error.returncode)
        except (OSError, ValueError):
            result = 'Unable to run signal-cli. Check the executable path and permissions.'
        else:
            return True, 'Signal message sent successfully.'

        log.warning('Unable to send Signal notification: {0}', result)
        return False, result
