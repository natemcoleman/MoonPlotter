"""Emails a file to the user from their own mail account (used for watercolor color references).

The address and password are typed into Tools > Email color references. They are kept in the user's home folder,
never in the project folder, so they can't end up in the repository. The password is stored as plain text, which
is why the dialog asks for an app password: it only works for mail and can be revoked at any time.

No Qt in this file.
"""
import json
import os
import smtplib
import ssl
from email.message import EmailMessage

SETTINGS_FILE = os.path.join(os.path.expanduser("~"), ".moonplotter", "email.json")
DEFAULT_SERVER = "smtp.gmail.com"
TIMEOUT_S = 30


def load_settings():
    """{'address', 'password', 'server', 'on'}; empty strings if email was never set up."""
    out = {'address': "", 'password': "", 'server': DEFAULT_SERVER, 'on': False}
    try:
        with open(SETTINGS_FILE, encoding='utf-8') as f:
            saved = json.load(f)
        out.update({k: type(out[k])(saved[k]) for k in out if k in saved})
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return out


def save_settings(settings):
    os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
    # opened so that only this user can read it (Windows: the home folder is private already)
    with os.fdopen(os.open(SETTINGS_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as f:
        json.dump(settings, f, indent=2)


def ready(settings):
    return bool(settings['on'] and settings['address'] and settings['password'])


def build_message(address, subject, text, path=None):
    msg = EmailMessage()
    msg['From'] = msg['To'] = address
    msg['Subject'] = " ".join(subject.split())
    msg.set_content(text)
    if path:
        with open(path, 'rb') as f:
            msg.add_attachment(f.read(), maintype='image', subtype='png', filename=os.path.basename(path))
    return msg


def send(settings, subject, text, path=None):
    """Sends the email to the user's own address. Raises IOError with a message that can be shown as it is."""
    host, _, port = settings['server'].strip().partition(':')
    host, port = host or DEFAULT_SERVER, int(port) if port.isdigit() else 465
    address = settings['address'].strip()
    msg = build_message(address, subject, text, path)
    context = ssl.create_default_context()
    try:
        if port == 465:
            server = smtplib.SMTP_SSL(host, port, timeout=TIMEOUT_S, context=context)
        else:
            server = smtplib.SMTP(host, port, timeout=TIMEOUT_S)
        with server:
            if port != 465:
                server.starttls(context=context)
            # Google shows app passwords in groups of four; the spaces are not part of them
            server.login(address, "".join(settings['password'].split()))
            server.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        raise IOError(f"{host} didn't accept the address and app password.")
    except ssl.SSLError as e:
        raise IOError(f"No secure connection to {host} ({e.__class__.__name__}). A virus scanner that checks "
                      "email can cause this.")
    except (OSError, smtplib.SMTPException) as e:
        raise IOError(f"Couldn't send through {host}: {e}")
