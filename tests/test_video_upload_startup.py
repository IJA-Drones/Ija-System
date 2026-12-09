"""The production factory must start with Central TI enforcement enabled."""
from unittest.mock import patch


def test_real_factory_starts_with_enforced_policy_for_video_queue():
    from config import Config
    from app import create_app
    from app.extensions import db
    from app.modules.gestao_ti.permissions import EXCLUSIONS, POLICY, validate_route_policy

    settings = dict(SQLALCHEMY_DATABASE_URI='sqlite:///:memory:',
                    SECRET_KEY='isolated-video-startup-test-only-secret',
                    DEBUG=True, TESTING=True,
                    AUDIT_SKYBOX_ENABLED=False, SECURITY_CONTROLS_ENABLED=False,
                    CSRF_PROTECTION_ENABLED=False, CSS_BUNDLE_AUTO_BUILD=False,
                    CENTRAL_TI_ENABLED=True, CENTRAL_TI_ENFORCE_PERMISSIONS=True)
    with patch.multiple(Config, create=True, **settings), patch('app.modules.backup.routes.start_daily_backup_scheduler'):
        app = create_app()
    try:
        validate_route_policy(app)
        assert POLICY['main.video_upload_session_cancel'] == {'POST': 'prefeitura.os.midias'}
        assert POLICY['main.video_upload_session_status'] == {'GET': 'prefeitura.os.consultar'}
        assert 'main.dev_video_uploads' in EXCLUSIONS
        assert 'main.dev_video_uploads_data' in EXCLUSIONS
        assert app.url_map.bind('').match('/dev/envios-videos')[0] == 'main.dev_video_uploads'
        assert app.url_map.bind('').match('/dev/envios-videos/data')[0] == 'main.dev_video_uploads_data'
        assert app.test_client().get('/healthz').status_code == 200
    finally:
        with app.app_context():
            db.session.remove()
            db.engine.dispose()
