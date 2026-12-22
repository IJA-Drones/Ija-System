"""Keep private media behind authenticated Flask routes, ahead of WhiteNoise."""

import posixpath

from flask import request
from werkzeug.wrappers import Response


def is_azul_recording_request():
    """Recordings need the same session checks as the chat despite their static URLs."""
    return (request.endpoint == 'static'
            and posixpath.normpath(request.view_args['filename']).lower().startswith('audio/azul-'))


class PrivateUploadsMiddleware:
    def __init__(self, application):
        self.application = application

    def __call__(self, environ, start_response):
        path = posixpath.normpath('/' + environ.get('PATH_INFO', '').lstrip('/')).lower()
        # WhiteNoise also exposes static files at the root. Only Flask's
        # /static/audio/ route checks the user's access to Azul recordings.
        if path.startswith('/audio/azul-') or any(
                path == prefix or path.startswith(prefix + '/') for prefix in ('/uploads', '/static/uploads')):
            return Response('Arquivo indisponível neste endereço.', status=404,
                            headers={'Cache-Control': 'private, no-store'})(environ, start_response)
        return self.application(environ, start_response)
