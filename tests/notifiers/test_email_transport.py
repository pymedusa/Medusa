# coding=utf-8
"""Email transport selection must preserve TLS requirements."""

import ssl
from email.mime.text import MIMEText

from medusa.notifiers import emailnotify

from mock import Mock

import pytest


@pytest.mark.parametrize('port, use_tls, implicit, starttls', [
    (465, False, True, False), (465, True, True, False), ('465', '1', True, False),
    (587, True, False, True), (25, '1', False, True), (25, False, False, False),
])
def test_email_transport(port, use_tls, implicit, starttls, monkeypatch):
    plain = Mock()
    secure = Mock()
    monkeypatch.setattr(emailnotify.smtplib, 'SMTP', plain)
    monkeypatch.setattr(emailnotify.smtplib, 'SMTP_SSL', secure)
    notifier = emailnotify.Notifier()
    assert notifier._sendmail('mail.test', port, 'from@test', use_tls, 'user', 'password', ['to@test'], MIMEText('hello'))
    factory = secure if implicit else plain
    unused = plain if implicit else secure
    unused.assert_not_called()
    assert factory.call_args.args == ('mail.test', int(port))
    smtp = factory.return_value
    assert smtp.starttls.called == starttls
    if implicit or starttls:
        context = factory.call_args.kwargs['context'] if implicit else smtp.starttls.call_args.kwargs['context']
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname
    smtp.login.assert_called_once_with('user', 'password')
    smtp.sendmail.assert_called_once()
    smtp.quit.assert_called_once()
    smtp.close.assert_called_once()


def test_smtps_failure_never_falls_back_to_plaintext(monkeypatch):
    secure = Mock(side_effect=ssl.SSLError('TLS handshake failed'))
    plain = Mock()
    monkeypatch.setattr(emailnotify.smtplib, 'SMTP_SSL', secure)
    monkeypatch.setattr(emailnotify.smtplib, 'SMTP', plain)
    notifier = emailnotify.Notifier()
    assert not notifier._sendmail('mail.test', 465, 'from@test', False, 'user', 'password', ['to@test'], MIMEText('hello'))
    plain.assert_not_called()
    assert 'TLS handshake failed' in notifier.last_err


def test_starttls_failure_does_not_send_credentials_or_message(monkeypatch):
    smtp = Mock()
    smtp.starttls.side_effect = ssl.SSLError('TLS rejected')
    monkeypatch.setattr(emailnotify.smtplib, 'SMTP', Mock(return_value=smtp))
    notifier = emailnotify.Notifier()
    assert not notifier._sendmail('mail.test', 587, 'from@test', True, 'user', 'password', ['to@test'], MIMEText('hello'))
    smtp.login.assert_not_called()
    smtp.sendmail.assert_not_called()
    smtp.close.assert_called_once()
